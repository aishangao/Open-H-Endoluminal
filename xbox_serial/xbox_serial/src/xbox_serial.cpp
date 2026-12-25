#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

#include "Uart.hpp"
#include "rclcpp/rclcpp.hpp"
#include "sensor_msgs/msg/joy.hpp"
#include "std_msgs/msg/u_int8_multi_array.hpp"

namespace
{
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
using Axes = std::array<uint8_t, 4>;
using Buttons = std::array<uint8_t, 4>;
constexpr Axes neutral{127, 127, 127, 127};

class XboxChassis : public rclcpp::Node
{
public:
    explicit XboxChassis(const rclcpp::NodeOptions &options = rclcpp::NodeOptions())
        : Node("xbox_serial", options)
    {
        const auto port = declare_parameter<std::string>("serial_port", "/dev/ttyUSB0");
        const auto footer = declare_parameter<int>("frame_footer", 0x21);
        if (footer != 0x21 && footer != 0x3f)
        {
            throw std::invalid_argument("frame_footer must be 33 (!) or 63 (?)");
        }
        const auto indices = declare_parameter<std::vector<int64_t>>("axis_indices", {0, 1, 2, 3});
        if (indices.size() != neutral.size() ||
            std::any_of(indices.begin(), indices.end(), [](int64_t index) { return index < 0; }))
        {
            throw std::invalid_argument("axis_indices must contain four nonnegative integers");
        }
        std::transform(indices.begin(), indices.end(), axis_indices_.begin(),
                       [](int64_t index) { return static_cast<size_t>(index); });
        button_indices_ = declare_parameter<std::vector<int64_t>>("button_indices", {0, 1, 2, 3});
        if (button_indices_.size() != Buttons{}.size() ||
            std::any_of(button_indices_.begin(), button_indices_.end(),
                        [](int64_t index) { return index < 0; }))
        {
            throw std::invalid_argument("button_indices must contain four nonnegative integers");
        }
        footer_ = static_cast<uint8_t>(footer);
        if (uart_.InitSerialPort(port) < 0)
        {
            throw std::runtime_error("Cannot open or configure serial port " + port);
        }
        tx_publisher_ = create_publisher<std_msgs::msg::UInt8MultiArray>(
            "~/tx", rclcpp::SensorDataQoS().keep_last(1));
        send(neutral);
        subscription_ = create_subscription<sensor_msgs::msg::Joy>(
            "joy", rclcpp::SensorDataQoS().keep_last(1),
            [this](const sensor_msgs::msg::Joy &msg) { receive(msg); });
        watchdog_ = create_wall_timer(50ms, [this] {
            if (Clock::now() - last_input_ >= 300ms)
            {
                send(neutral);
            }
        });
        RCLCPP_INFO(get_logger(), "Listening on joy, sending 115200 8N1 to %s", port.c_str());
    }

    ~XboxChassis() override
    {
        send(neutral);
    }

private:
    void receive(const sensor_msgs::msg::Joy &msg)
    {
        Axes axes = neutral;
        for (size_t i = 0; i < axes.size(); ++i)
        {
            const auto index = axis_indices_[i];
            if (index >= msg.axes.size() || !std::isfinite(msg.axes[index]))
            {
                send(neutral);
                return;
            }
            // ROS joy reverses SDL's axes. Restore the original evdev direction.
            const float axis = std::clamp(-msg.axes[index], -1.0f, 1.0f);
            axes[i] = static_cast<uint8_t>((axis + 1.0f) * 127.5f);
        }

        Buttons buttons{};
        for (size_t i = 0; i < buttons.size(); ++i)
        {
            const auto index = static_cast<size_t>(button_indices_[i]);
            buttons[i] = index < msg.buttons.size() && msg.buttons[index] != 0;
        }

        last_input_ = Clock::now();
        send(axes, buttons);
    }

    void send(const Axes &axes, const Buttons &buttons = {})
    {
        uart_.ClearWriteBuff();
        uart_.writeBuff[2] = 0x01;
        std::copy(axes.begin(), axes.end(), uart_.writeBuff + 3);
        std::copy(buttons.begin(), buttons.end(), uart_.writeBuff + 3 + axes.size());
        uart_.writeBuff[Uart::write_length - 1] = footer_;
        if (uart_.WriteBuffer(uart_.writeBuff) != static_cast<int>(Uart::write_length))
        {
            RCLCPP_ERROR_THROTTLE(get_logger(), *get_clock(), 2000, "Serial frame write failed");
            return;
        }
        // A shutdown frame may be written after the ROS context has stopped.
        if (rclcpp::ok(get_node_base_interface()->get_context()))
        {
            std_msgs::msg::UInt8MultiArray message;
            message.data.assign(uart_.writeBuff, uart_.writeBuff + Uart::write_length);
            tx_publisher_->publish(message);
        }
    }

    Uart uart_;
    std::vector<int64_t> button_indices_;
    std::array<size_t, 4> axis_indices_{};
    uint8_t footer_{0x21};
    Clock::time_point last_input_{Clock::now()};
    rclcpp::Publisher<std_msgs::msg::UInt8MultiArray>::SharedPtr tx_publisher_;
    rclcpp::Subscription<sensor_msgs::msg::Joy>::SharedPtr subscription_;
    rclcpp::TimerBase::SharedPtr watchdog_;
};
}

int main(int argc, char **argv)
{
    rclcpp::init(argc, argv);
    int status = 0;
    try
    {
        rclcpp::spin(std::make_shared<XboxChassis>());
    }
    catch (const std::exception &error)
    {
        RCLCPP_ERROR(rclcpp::get_logger("xbox_serial"), "%s", error.what());
        status = 1;
    }
    rclcpp::shutdown();
    return status;
}
