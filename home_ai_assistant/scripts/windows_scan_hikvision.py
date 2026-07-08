import argparse
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor, as_completed


COMMON_PORTS = [80, 443, 554, 8000, 8080, 8899]


def check_port(host, port, timeout):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((str(host), port)) == 0
    finally:
        sock.close()


def scan_host(host, ports, timeout):
    open_ports = []
    for port in ports:
        if check_port(host, port, timeout):
            open_ports.append(port)
    return str(host), open_ports


def main():
    parser = argparse.ArgumentParser(description="Windows 下扫描海康摄像头常见端口")
    parser.add_argument(
        "--subnet",
        default="192.168.1.0/24",
        help="要扫描的网段，例如 192.168.1.0/24",
    )
    parser.add_argument(
        "--ports",
        default=",".join(str(port) for port in COMMON_PORTS),
        help="逗号分隔端口列表，默认 80,443,554,8000,8080,8899",
    )
    parser.add_argument("--timeout", type=float, default=0.3, help="单端口超时时间")
    parser.add_argument("--workers", type=int, default=64, help="并发数量")
    args = parser.parse_args()

    network = ipaddress.ip_network(args.subnet, strict=False)
    ports = [int(item.strip()) for item in args.ports.split(",") if item.strip()]

    print(f"扫描网段：{network}")
    print(f"扫描端口：{ports}")
    print("发现开放端口的设备：")

    found = False
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(scan_host, host, ports, args.timeout)
            for host in network.hosts()
        ]
        for future in as_completed(futures):
            host, open_ports = future.result()
            if open_ports:
                found = True
                print(f"  {host}: {', '.join('tcp/' + str(port) for port in open_ports)}")

    if not found:
        print("  未发现开放目标端口的设备。请检查网线、供电、网段和摄像头 IP。")


if __name__ == "__main__":
    main()
