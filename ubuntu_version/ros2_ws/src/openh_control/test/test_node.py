"""Exercise the ROS entry point with stubbed imports, never touching USB."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import sys

from openh_control.control_node import main


class EntryPointTests(TestCase):
    def setUp(self):
        ros = Mock()
        node = Mock()
        node.declare_parameter.side_effect = lambda key, default: SimpleNamespace(value=default)
        pub = node.create_publisher.return_value
        ros.spin.side_effect = lambda n: node.create_timer.call_args.args[1]()
        modules = {
            "rclpy": ros,
            "rclpy.executors": SimpleNamespace(ExternalShutdownException=RuntimeError),
            "rclpy.node": SimpleNamespace(Node=Mock(return_value=node)),
            "rclpy.qos": SimpleNamespace(QoSProfile=SimpleNamespace,
                                         ReliabilityPolicy=SimpleNamespace(BEST_EFFORT=2)),
            "sensor_msgs.msg": SimpleNamespace(Joy=object),
            "std_msgs.msg": SimpleNamespace(String=SimpleNamespace),
        }
        self.ros, self.node, self.pub, self.modules = ros, node, pub, modules

    def test_close_before_start_never_opens_port(self):
        params = {"gui": True, "hardware": True, "serial_port": "mock"}
        self.node.declare_parameter.side_effect = lambda k, d: SimpleNamespace(value=params.get(k, d))
        self.node.get_parameter.return_value.value = False
        with patch.dict(sys.modules, self.modules), patch("openh_control.gui.Window") as ui, \
                patch("openh_control.control_node.UsbTransport") as usb:
            window = ui.return_value
            window.closed, window.running, window.reason = False, False, ""
            window.root.update.side_effect = lambda: setattr(window, "closed", True)
            main([])
            usb.assert_not_called()
            window.root.destroy.assert_called_once()

    def test_default_offline_subscription_and_cleanup(self):
        ros, node, pub = self.ros, self.node, self.pub
        with patch.dict(sys.modules, self.modules), patch("openh_control.control_node.UsbTransport") as usb:
            main([])
            usb.assert_not_called()
        args = node.create_subscription.call_args.args
        self.assertEqual((args[1], args[3].depth), ("/joy", 1))
        self.assertEqual(node.create_timer.call_args.args[0], .02)
        self.assertEqual(pub.publish.call_args.args[0].data, "WAITING")
        node.destroy_node.assert_called_once()
        ros.shutdown.assert_called_once()

    def test_unconfirmed_usb_stop_reported_before_exit(self):
        params = {"hardware": True, "serial_port": "mock"}
        self.node.declare_parameter.side_effect = lambda k, d: SimpleNamespace(value=params.get(k, d))
        self.node.get_parameter.return_value.value = False
        with patch.dict(sys.modules, self.modules), patch("openh_control.control_node.UsbTransport") as usb:
            worker = usb.return_value
            worker.ack = None
            worker.reason = "disconnect"
            worker.stop_confirmed = False
            worker.is_alive.return_value = False

            def spin(node):
                node.create_timer.call_args.args[1]()
                node.get_logger().error.assert_called_once()
                self.assertEqual(self.pub.publish.call_args.args[0].data, "STOPPED")
                worker.join.assert_not_called()

            self.ros.spin.side_effect = spin
            main([])
            worker.join.assert_called_once()
