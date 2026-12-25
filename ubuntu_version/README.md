# OpenH Ubuntu · WP04

Phase 6 已完成 Windows 离线集成测试。使用模拟 Joy 消息、实际控制算法和 USB 工作线程、内存串口应答端。覆盖使能、移动、暂停、恢复、回中、手柄断流及运动中串口断开。STOPPED 表示控制会话已终止，须另看终端或窗口中的 USB 停止应答状态。尚未在 ROS 2 环境构建或验证实物。

## Ubuntu 首次离线复查

以下命令供装好 ROS 2 Humble、colcon 和依赖后使用。先在 Ubuntu 的本地文件系统中打开 `ubuntu_version/ros2_ws`。不要把 Windows 的构建产物复制过来。

```bash
source /opt/ros/humble/setup.bash
colcon build --packages-select openh_control --symlink-install
source install/setup.bash
colcon test --packages-select openh_control
colcon test-result --verbose
```

在已加载环境的终端用 `ros2 topic info /joy -v` 确认只有一个标准布局发布者。独立测试时如无发布者，可在另一已加载环境的终端运行 `ros2 run joy game_controller_node --ros-args -p autorepeat_rate:=20.0 -p deadzone:=0.05`。不需要启动机械臂串口桥。先用 `ros2 topic echo /joy` 核对方向和按键，再分别运行下面两种离线模式，核对确认、使能、暂停、回中和输入中断。实物联调另行安排。

## ROS 2 手柄入口

安装依赖、构建工作空间并加载环境后，任选一种模式启动。默认不访问串口。两种模式均需要已有的 /joy 发布者才能移动仿真目标。

```sh
ros2 launch openh_control control.launch.py             # 无界面
ros2 launch openh_control control.launch.py gui:=true   # Tkinter
```

两种模式优先读取 `$XDG_CONFIG_HOME/openh_control/installation.yaml`（默认 `~/.config/openh_control/installation.yaml`），不存在时读取包内配置。用户文件损坏时拒绝启动。GUI 的「应用参数」仅本次生效，「保存为默认参数」校验后原子替换用户文件，只保存安装角。点击开始会重新验证输入并锁定参数。橙色圈是起始姿态，绿色点是模型目标。运行中失焦、Esc 或关窗结束会话，无界面使用 Ctrl+C 退出。实物模式仍需人工确认及使能。

本包只订阅已有的 `/joy`（sensor_msgs/msg/Joy，best effort，深度 1），不启动手柄驱动或同学的串口桥。使用单个 game_controller_node 发布者，按同学的默认配置每秒重复 20 次、逐轴死区 0.05。假设 X 向右为 -axes[0]、Y 向上为 axes[1]，LB 和十字键下分别为 buttons[9]、buttons[12]。实际按键和方向待核对，不适用于未验证的原始 joy_node 布局。

控制定时器目标 50 Hz，缓存消息不刷新输入时间。Joy 时间戳须使用同机系统时间。首次输入和待机应答到达前显示 WAITING。过期、布局错误或失去通信会锁定 STOPPED，须退出重启。状态通过 `/openh/control_state`（std_msgs/msg/String）发布。离线模式模拟理想应答，不能代表实际 USB 延时。

启动参数 `loaded` 默认 true（20° 模型），false 选择裸轴模型。仅 `hardware` 显式开启并指定 `serial_port` 才启动真实 USB 线程。当前未做实机验收，禁止将离线测试结果视为带载许可。

## ESP32 USB 接口

通信线程只适配 `firmware/` 中的 `openh_pwm`，与 PlatformIO 默认的 `openh_usb` 模拟协议不兼容。导入及构造不打开串口。启动线程会访问真实设备，指定端口或自动选择唯一匹配 303A:1001 的设备。

- 每个会话创建一个 `UsbTransport(controller.limits)`。115200，28 字节网络序帧，CRC32、令牌、序号及参数回显检查。CFG 配置后用 IDL 保持待机，首次有效 IDL 应答后才提供 `ack`。
- 先读取 `ack`，再取单调时间并调用控制器。通过 `submit(command, stamp)` 传入本次指令与原始计算时间。ARM 只能发送配置起点，PWM 每侧每帧最多变化 1 μs，应答后等待 21 ms。暂停仍需续发目标。
- 活动指令有效期及单帧应答超时均为 100 ms。停止或异常时尝试 STP。退出前调用 `stop()` 和 `join()`，检查 `reason` 及 `stop_confirmed`。未收到停止应答时不能假定输出已关闭。禁止自动重连使能。

## 离线控制接口

每次会话新建 `Controller([89, 91], loaded=True)`。初始角由调用者传入，裸轴用 `loaded=False`（15°、1400–1600 μs）。待机握手后由外部每 20 ms 调用 `tick(now, pad, ack)`。时间均用同一单调时钟的秒数，缓存的输入和应答不能刷新原时间戳。输入为驱动处理后的归一化 X/Y、LB 和十字键下。ACK 必须先由通信层校验，表示指令应答，不代表实测位置。

- 首先松开 LB，摇杆居中后按住 LB 两秒，再松开并重新按下使能。首次目标为双侧 1500 μs。松开暂停，回中后重新按下恢复。
- 径向死区 0.10，倾角平面按实际周期以 2°/s 推进。上一目标未应答时暂停推进。按住 LB、居中点按十字键下返回安装姿态。松开 LB 或拨杆均取消回中并暂停。
- 输入或应答年龄达到 100 ms、失焦或周期异常时锁定 STOPPED。调用方须区别待机与停止状态，停止时请求关闭输出并结束会话。当前仅返回指令，不操作硬件。

在 `ubuntu_version` 下使用 Python 3.10+、NumPy、SciPy、PySerial、PyYAML、Tkinter 运行测试，无需 ROS、CAD 文件或设备。没有图形显示时跳过隐藏窗口测试。

```sh
cd ros2_ws/src/openh_control
python -B -m unittest discover -s test -v
```

包内 `config/mechanism.json` 固化 Windows V5 台架运行参数，左右外孔半径 24 mm、球心距 49 mm、模型倾角上限 20°。几何坐标沿用原盖板坐标系（右、上、前），长度单位 mm。

- `kinematics.forward([left, right])` 将左右曲柄绝对角转换为倾角平面 [X, Y]。`inverse([X, Y])` 执行逆解。两者输入输出均为度。
- `workspace_limits.scan` 沿单位方向返回几何和叠加曲柄限位后的有符号行程，单位为度。
- `config/installation.yaml` 的左 89°、右 91° 是 1500 μs 对应的预设安装角，与模型零倾角不同。预设值不代表实测轴位。

Windows 离线对照覆盖 576 组逆解（含越界拒绝）、84 组正解和 648 组扫描。未验证 Ubuntu 构建、实际机械行程或碰撞边界。包维护者邮箱与许可待确定。
