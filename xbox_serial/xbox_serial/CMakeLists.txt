cmake_minimum_required(VERSION 3.8)
project(xbox_serial)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(std_msgs REQUIRED)

add_library(chassis_uart STATIC serial/sources/Uart.cpp serial/sources/Queue_T.cpp)
target_include_directories(chassis_uart PUBLIC serial/include)

add_executable(run src/xbox_serial.cpp)
target_compile_features(run PRIVATE cxx_std_17)
target_link_libraries(run chassis_uart)
ament_target_dependencies(run rclcpp sensor_msgs std_msgs)

install(TARGETS run DESTINATION lib/${PROJECT_NAME})
install(PROGRAMS scripts/joy_panel DESTINATION lib/${PROJECT_NAME})
install(DIRECTORY launch DESTINATION share/${PROJECT_NAME})
install(FILES LICENSE 通信协议.md DESTINATION share/${PROJECT_NAME})
ament_package()
