#include "Uart.hpp"

Uart::~Uart()
{
    if (fd >= 0)
    {
        close(fd);
    }
}

int Uart::InitSerialPort(std::string dev)
{
    uart_dev = dev;
    OpenPort(dev);
    if (fd >= 0 && !SetUp(115200, 0, 8, 1))
    {
        close(fd);
        fd = -1;
    }
    return fd;
}

/**
 * @brief 检测串口是否在线
 *
 * @return true 在线
 * @return false 离线
 */
bool Uart::IsSerialPortOnline()
{
    std::ifstream file(uart_dev.c_str());
    return file.good();
}

/**
 * @brief 读串口
 */
int Uart::ReadBuffer()
{
    memset(readBuff, 0, sizeof(readBuff));
    return read(fd, &readBuff, uart_length);
}

/**
 * @brief 写串口
 */
int Uart::WriteBuffer(uint8_t *writeBuff)
{
    size_t sent = 0;
    while (sent < write_length)
    {
        const ssize_t count = write(fd, writeBuff + sent, write_length - sent);
        if (count < 0 && errno == EINTR)
        {
            continue;
        }
        if (count <= 0)
        {
            return -1;
        }
        sent += count;
    }
    return sent;
}

/**
 * @brief 发送兼容Vofa JustFloat协议的串口数据
 *
 * @param pData 待发送的浮点数数据
 * @param data_size 待发送的浮点数数据长度
 * @return int -1表示发送失败，其他表示发送成功
 */
int Uart::WriteVofaJustFloat(uint8_t *pData, size_t data_size)
{
    if (pData == NULL)
        return -1;

    return write(fd, pData, data_size);
}

/**
 * @brief 打印读到的串口
 */
void Uart::ShowReadBuff()
{
    printf("readBuff: ");
    for (size_t i = 0; i < uart_length; i++)
        printf("%x ", readBuff[i]);
    printf("\n");
}

/**
 * @brief 打印写的串口
 */
void Uart::ShowWriteBuff(uint8_t *writeBuff)
{
    if (writeBuff == NULL)
        return;

    printf("writeBuff: ");
    for (size_t i = 0; i < write_length; i++)
        printf("%x ", writeBuff[i]);
    printf("\n");
}

/**
 * @brief 清空writeBuff并加上头尾帧
 */
void Uart::ClearWriteBuff()
{
    /*清空*/
    memset(writeBuff, 0, sizeof(writeBuff));

    /*头帧*/
    writeBuff[0] = '?';
    writeBuff[1] = '!';

    /*尾帧*/
    writeBuff[write_length - 1] = '!';
}

/**
 * @brief 使用 select 函数堵塞,监听串口文件描述符的可读事件
 */
int Uart::Select()
{
    FD_ZERO(&rfds);
    FD_SET(fd, &rfds);
    return select(fd + 1, &rfds, NULL, NULL, NULL);
}
int Uart::Select(timeval timeout)
{
    FD_ZERO(&rfds);
    FD_SET(fd, &rfds);
    return select(fd + 1, &rfds, NULL, NULL, &timeout);
}

/**
 * @brief 将收到的串口帧加入队列
 */
void Uart::PushreadBuffToQueue(ssize_t read_length)
{
    if (read_length == 0)
    {
        for (size_t i = 0; i < uart_length; i++)
            readBuff_queue.push(readBuff[i]);
    }
    else
    {
        for (size_t i = 0; i < read_length; i++)
            readBuff_queue.push(readBuff[i]);
    }
}

/**
 * @brief 从队列中提取对齐好的数据
 * @param *pData 提取到的数据的数组指针
 * @return 0表示队列长度不足，-1表示提取失败，1表示提取成功
 */
int8_t Uart::GetAlignedFromQueue(uint8_t *pData)
{
    if (uart_length > readBuff_queue.size())
    {
        return 0;
    }

    /*判断队列长度与数据帧长度*/
    while (uart_length <= readBuff_queue.size())
    {
        if (readBuff_queue[0] == '?' &&
            readBuff_queue[1] == '!' &&
            readBuff_queue[uart_length - 1] == '!')
        {
            /*队列中存在合法数据，赋值并返回*/
            for (uint8_t i = 0; i < uart_length; i++)
            {
                pData[i] = readBuff_queue.pop();
            }

            return 1;
        }
        else
        {
            /*队首的数据不合法，出队*/
            readBuff_queue.pop();
        }
    }

    return -1;
}

/**
 * @brief 打开串口并返回串口设备文件描述
 * @param dev 打开串口名称
 */
void Uart::OpenPort(std::string dev)
{
    fd = open(dev.c_str(), O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
    {
        return;
    }

    int DTR_flag;
    DTR_flag = TIOCM_DTR;           // TIOCM_DTR表示终端设备已经准备好
    ioctl(fd, TIOCMBIS, &DTR_flag); // Set RTS pin
    return;
}

/**
 * @brief 设置串口
 * @param speed 波特率
 * @param flow_ctrl 数据流控制方式
 * @param databits 数据位
 * @param stopbits 停止位
 */
bool Uart::SetUp(int speed, int flow_ctrl, int databits, int stopbits)
{
    struct termios options;
    /*tcgetattr(fd,&options)得到与fd指向对象的相关参数，并将它们保存于options，
    该函数还可以测试配置是否正确，该串口是否可用等。
    若调用成功，函数返回值为0，若调用失败，函数返回值为1。
    */
    if (tcgetattr(fd, &options))
    {
        perror("SetupSerial error 1 ");
        return false;
    }

    cfmakeraw(&options);

    /*波特率*/
    int speed_arr[] = {B9600, B19200, B115200, B230400, B460800, B500000, B576000, B921600, B1000000, B1152000, B1500000, B2000000, B2500000, B3000000, B3500000, B4000000};
    int name_arr[] = {9600, 19200, 115200, 230400, 460800, 500000, 576000, 921600, 1000000, 1152000, 1500000, 2000000, 2500000, 3000000, 3500000, 4000000};

    // 设置串口输入波特率和输出波特率
    for (size_t i = 0; i < sizeof(speed_arr) / sizeof(int); i++)
    {
        if (speed == name_arr[i])
        {
            cfsetispeed(&options, speed_arr[i]);
            cfsetospeed(&options, speed_arr[i]);
        }
    }

    // 修改控制模式，保证程序不会占用串口
    options.c_cflag |= CLOCAL;
    // 修改控制模式，使得能够从串口中读取输入数据
    options.c_cflag |= CREAD;

    // 设置数据流控制
    switch (flow_ctrl)
    {
    case 0:                          // 不使用流控制
        options.c_cflag &= ~CRTSCTS; // 默认
        break;
    case 1: // 使用硬件流控制
        options.c_cflag |= CRTSCTS;
        break;
    case 2: // 使用软件流控制
        options.c_cflag |= IXON | IXOFF | IXANY;
        break;
    }

    // 使用数据位掩码清空数据位设置
    options.c_cflag &= ~CSIZE;
    // 设置数据位
    switch (databits)
    {
    case 5:
        options.c_cflag |= CS5;
        break;
    case 6:
        options.c_cflag |= CS6;
        break;
    case 7:
        options.c_cflag |= CS7;
        break;
    case 8:
        options.c_cflag |= CS8; // 默认
        break;
    default:
        fprintf(stderr, "Unsupported data size\n");
        return false;
    }

    // 设置停止位
    switch (stopbits)
    {
    case 1:
        options.c_cflag &= ~CSTOPB;
        break; // 默认
    case 2:
        options.c_cflag |= CSTOPB;
        break;
    default:
        fprintf(stderr, "Unsupported stop bits\n");
        return false;
    }

    // 修改输出模式，原始数据输出
    options.c_oflag &= ~OPOST;

    options.c_lflag &= ~(ICANON | ECHO | ECHOE | ISIG);
    options.c_iflag &= ~(BRKINT | ICRNL | INPCK | ISTRIP | IXON);

    // 设置等待时间和最小接收字符
    options.c_cc[VTIME] = 1; /* 读取一个字符等待1*(1/10)s */
    options.c_cc[VMIN] = 1;  /* 读取字符的最少个数为1 */
    // 如果发生数据溢出，接收数据，但是不再读取 刷新收到的数据但是不读
    tcflush(fd, TCIFLUSH);

    // 激活配置 (将修改后的termios数据设置到串口中）
    if (tcsetattr(fd, TCSANOW, &options) != 0)
    {
        perror("serial parameter set error!");
        return false;
    }
    return true;
}