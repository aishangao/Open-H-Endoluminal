"""ROS 2 entry point. Offline by default, single-threaded callbacks."""
import time

from .controller import Ack, Controller, PERIOD, TIMEOUT
from .joy_adapter import JoyAdapter
from .installation import KEYS, load_defaults
from .state_machine import State
from .transport import UsbTransport


class ControlLoop:
    """Timer and Joy callbacks shared by ROS and offline tests."""

    def __init__(self, controller, link=None):
        self.controller = controller
        self.link = link
        self.joy = JoyAdapter()
        self.started = False

    def stop(self, reason):
        command = self.controller.stop(reason)
        if self.link is not None:
            self.link.stop(reason)
        return command

    def receive(self, msg, ros_ns, now):
        if self.controller.session.state == State.STOPPED:
            return
        try:
            self.joy.receive(msg, ros_ns, now)
            # Observe return interruptions even if the stick recentres before tick().
            session = self.controller.session
            if session.state == State.RETURNING:
                session.update(self.joy.latest)
        except ValueError as exc:
            self.stop(str(exc))

    def tick(self, clock=time.monotonic):
        c = self.controller
        if c.session.state == State.STOPPED:
            return self.stop(c.reason)
        link = self.link
        ack = link.ack if link is not None else None
        now = clock()
        if link is None:
            # Ideal command echo for geometry preview only.
            ack = Ack(now, c.target or (0, 0))
        elif not link.is_alive():
            return self.stop(link.reason or "USB worker exited")
        if not self.started:
            if ack is None or self.joy.latest is None:
                return None
            if now - self.joy.latest.stamp >= TIMEOUT:
                return None
            self.started = True
        command = c.tick(now, self.joy.sample(), ack)
        if link is not None:
            link.submit(command, now)
        return command


def main(args=None):
    import rclpy
    from rclpy.executors import ExternalShutdownException
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import Joy
    from std_msgs.msg import String

    rclpy.init(args=args)
    node = Node("openh_control")
    link = None
    window = None
    try:
        def param(key, default):
            return node.declare_parameter(key, default).value

        initial = [param(key, value) for key, value in zip(KEYS, load_defaults())]
        loaded = param("loaded", True)
        controller = Controller(initial, loaded=loaded)
        device = param("serial_port", "")
        hardware = param("hardware", False)
        if hardware and (not device or node.get_parameter("use_sim_time").value):
            raise ValueError("hardware requires explicit serial_port and system time")
        if param("gui", False):
            from .gui import Window
            window = Window(controller, loaded, device if hardware else None)
            while rclpy.ok() and not window.closed and not window.running:
                window.root.update()
                time.sleep(.01)
            if window.closed or not rclpy.ok():
                return
            controller = window.controller
        if hardware:
            link = UsbTransport(controller.limits, device)
        loop = ControlLoop(controller, link)
        pub = node.create_publisher(String, "/openh/control_state", 1)
        last_state = None
        last_stop = None
        next_draw = 0.

        def receive(msg):
            loop.receive(msg, node.get_clock().now().nanoseconds, time.monotonic())

        def timer():
            nonlocal last_state, last_stop, next_draw
            command = loop.tick()
            state = command.state.name if command else "WAITING"
            detail = command.reason if command else "waiting for /joy and standby"
            if link is not None and state == "STOPPED":
                if link.is_alive():
                    status = "等待 USB 停止应答"
                elif link.stop_confirmed:
                    status = "已收到 USB 停止应答"
                else:
                    status = "USB 停止未确认，请核查设备"
                if status != last_stop:
                    log = node.get_logger()
                    if not link.is_alive() and not link.stop_confirmed:
                        log.error(status)
                    else:
                        log.info(status)
                    last_stop = status
                detail = f"{status} · {detail}"
            if state != last_state:
                node.get_logger().info(f"{state} {detail}")
                last_state = state
            pub.publish(String(data=state))
            if window is not None and time.monotonic() >= next_draw:
                window.draw(state, detail if command else "")
                next_draw = time.monotonic() + .04

        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        node.create_subscription(Joy, "/joy", receive, qos)
        node.create_timer(PERIOD, timer)
        node.get_logger().info(f"hardware={hardware}, installation angles={controller.initial}")
        if link is not None:
            link.start()
        if window is None:
            rclpy.spin(node)
        else:
            while rclpy.ok() and not window.closed:
                window.root.update()
                if window.closed:
                    loop.stop(window.reason or "window closed")
                    break
                rclpy.spin_once(node, timeout_sec=.003)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if link is not None and link.ident is not None:
            link.stop()
            link.join()
            if not link.stop_confirmed:
                print("USB STOP NOT CONFIRMED:", link.reason, flush=True)
        if window is not None:
            if window.reason:
                print(window.reason, flush=True)
            window.root.destroy()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
