# Open-H-Endoluminal · Ubuntu 开发交接

**从 Phase 7 的离线联调开始。** 目标是在个人电脑的 Ubuntu 22.04 上验证 ROS 2 Humble、Xbox 输入和球铰控制界面，再考虑部署到实验室工控机。本轮保持 `hardware:=false`。不要启动机械臂串口桥、连接执行器、烧录固件或驱动实物。后续实物操作、提交和推送须另获明确授权。

## 给新 Codex 会话的第一条消息

> 请阅读仓库根目录 AGENTS.md、ubuntu_version/HANDOVER.md 和 ubuntu_version/README.md。继续 Phase 7，先只读检查 Ubuntu、ROS 2 Humble、Python、colcon 和 joy 的安装状态，列出缺失项。环境具备后在 ubuntu_version/ros2_ws 构建、测试，先验证无界面模式和 Tkinter 离线仿真。保持硬件输出关闭，不改同学的包，不上传。区分实际通过、跳过和待验证的项目。

## 工作区与基线

Windows 端代码基线为 `ef7e5ed`。GitHub 仓库保留早期项目目录，根目录历史说明可能仍提及树莓派。当前球铰控制版本以本目录的 [README](README.md) 和 [ROS 2 包](ros2_ws/src/openh_control/) 为准。无需 Windows CAD 工程。同学的 [xbox_serial 0.2.0](../xbox_serial/xbox_serial/) 保留在工作空间外，不随下述构建自动编译。独立联调只需官方 `joy` 驱动。

首次下载时在 Ubuntu 终端执行以下命令。已有仓库时直接进入原目录并先检查本地修改。

```bash
cd ~
git clone https://github.com/aishangao/Open-H-Endoluminal.git
cd Open-H-Endoluminal
git log -1 --oneline
git status --short
code .
```

未安装 VS Code 命令行入口时，直接用 Codex 打开 `~/Open-H-Endoluminal`。聊天记录无需迁移。仓库为公开仓库，不要提交本机配置、凭据和实验数据。

## 已验证到哪里

| 阶段 | 已完成的工作与验证边界 |
| --- | --- |
| 1 运动学 | 独立 V5 模型。与 Windows 对照 576 组逆解、84 组正解、648 组限位扫描，计算结果一致。 |
| 2 控制 | 方向归一化、动态限位、使能、暂停和回中，通过模拟输入验证。 |
| 3 通信 | 独立 USB 线程，500 组编码对照一致。使用内存串口模拟固件应答。 |
| 4 ROS 2 | 已写订阅、定时器和状态发布。Windows 测试替代了 ROS 运行时。 |
| 5 双模式 | 无界面及 Tkinter 共用控制逻辑。验证过隐藏窗口和临时配置读写。 |
| 6 集成 | Windows 交接前重新运行 34 项测试，全部通过。含断流、USB 断开及两次控制周期之间短暂拨杆取消回中的回归测试。 |

尚未验证 Ubuntu 构建、真实 ROS 消息与调度、可见窗口效果、手柄映射、串口时延、PWM 波形及带载运动。Windows 打包检查不能代替 colcon 构建。包维护者邮箱和许可仍是占位信息。

## Phase 7 操作顺序

1. 在仓库根目录执行环境检查。依赖清单见 [package.xml](ros2_ws/src/openh_control/package.xml)。优先核对系统 Python 与 ROS 使用的解释器，避免误用其他虚拟环境。

```bash
cat /etc/os-release
ls /opt/ros
command -v python3 colcon
source /opt/ros/humble/setup.bash
ros2 pkg executables joy
python3 -c "import rclpy, sensor_msgs, std_msgs, numpy, scipy, serial, yaml, tkinter"
```

2. 按 [README 的首次离线复查](README.md#ubuntu-首次离线复查) 构建并执行测试。每个新终端都要加载 Humble 和工作空间的 setup.bash。核查测试明细，尤其是因没有图形显示而跳过的 Tkinter 测试。
3. 先查 `ros2 topic info /joy -v`。已有标准发布者时直接复用，没有时按 README 单独启动官方驱动。不要重复启动。检查 `ros2 topic echo /joy` 和 `ros2 topic hz /joy`，确认摇杆方向、按键和时间戳。20 Hz 是输入不变时的重复频率。
4. 分别运行下列两条启动命令，每次只启动一个控制节点。在另一个已加载环境的终端执行 `ros2 topic echo /openh/control_state`。GUI 点击「开始仿真」后才订阅输入。

```bash
ros2 launch openh_control control.launch.py hardware:=false
ros2 launch openh_control control.launch.py hardware:=false gui:=true
```

5. 核对下表。最后停止独立运行的手柄发布者，确认输入过期进入 STOPPED，恢复发布也不会自动使能。重启控制节点后再测试下一项。记录异常现象时区分控制指令、固件应答和实测位置，默认不保存实验数据。

| 操作 | 预期结果 |
| --- | --- |
| 摇杆居中，先松开 LB，再长按两秒 | CONFIRM → RELEASE |
| 松开，再按住 LB | READY → ACTIVE，初始目标双侧 1500 μs |
| 向右或向上拨杆 | 模型 X 或 Y 增大，回中保持目标 |
| 松开 LB | PAUSED，保持最后目标，重新居中按 LB 恢复 |
| 保持 LB、摇杆居中点按十字键下 | RETURNING，回到应用的安装姿态后恢复 ACTIVE |
| 回中时松开 LB 或拨杆 | 取消回中并暂停 |
| GUI 运行时失焦、Esc、关窗，或无界面 Ctrl+C | 结束会话 |

## 代码与信号

采用单个 `openh_control` 节点，Tkinter 可选，USB 独立线程。上位机计算姿态和脉宽。与 UR5 侧仅共享 `/joy`，不用同学的 12 字节串口协议。联合运行前仍须确认机械臂侧的实际按键分配。

- [输入适配](ros2_ws/src/openh_control/openh_control/joy_adapter.py) 读取标准 `sensor_msgs/msg/Joy`，预期右为 `-axes[0]`、上为 `axes[1]`、LB 为 `buttons[9]`、十字键下为 `buttons[12]`。驱动逐轴死区 0.05，应用径向死区 0.10。
- [节点入口](ros2_ws/src/openh_control/openh_control/control_node.py) 以 50 Hz 为调度目标。[控制器](ros2_ws/src/openh_control/openh_control/controller.py) 按实际周期以 2°/s 在倾角平面推进，等待上一对目标脉宽应答。曲柄半径 24 mm，连杆球心距 49 mm，带载模型上限 20°、裸轴 15°。模型上限不能当作实测机械边界。
- [配置](ros2_ws/src/openh_control/openh_control/installation.py) 默认左 89°、右 91°，对应 1500 μs 的安装角。GUI「应用参数」仅本次有效，「保存为默认参数」写入用户目录，两个模式共用。每次仍需人工确认起点。
- [通信线程](ros2_ws/src/openh_control/openh_control/transport.py) 与 [协议](ros2_ws/src/openh_control/openh_control/protocol.py) 使用 28 字节 USB 帧。每轴每帧最多改变 1 μs。输入、ACK 和活动目标有效期均为 100 ms。STOPPED 不代表硬件已关闭，须区分停止应答和实际输出。离线预览只模拟理想应答。
