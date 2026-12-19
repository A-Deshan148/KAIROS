import socket
import time

# --- TEST VARIABLES ---
PI_IP = "10.42.0.1"   # <--- CHANGE THIS to your Pi's hotspot IP
PORT = 5001
START_RATE_MBPS = 10
END_RATE_MBPS = 100
STEP_SIZE_MBPS = 10
TEST_DURATION_PER_RATE = 5   # seconds to send per rate

CHUNK_SIZE = 64 * 1024       # 64 KB: small enough for smooth pacing, big enough for low overhead
PAYLOAD = b"X" * CHUNK_SIZE


def send_traffic(target_mbps):
    print(f"\n[Laptop] Starting test at {target_mbps} Mbps...")

    # 1 Mbps = 125,000 bytes per second
    target_bytes_per_sec = target_mbps * 125_000

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    try:
        s.connect((PI_IP, PORT))

        total_sent = 0
        start = time.perf_counter()
        end = start + TEST_DURATION_PER_RATE

        while True:
            now = time.perf_counter()
            if now >= end:
                break

            s.sendall(PAYLOAD)
            total_sent += CHUNK_SIZE

            # When SHOULD this many bytes have been sent at the target rate?
            expected_time = start + total_sent / target_bytes_per_sec
            sleep_for = expected_time - time.perf_counter()
            if sleep_for > 0:
                time.sleep(sleep_for)

        elapsed = time.perf_counter() - start
        actual_mbps = (total_sent * 8) / elapsed / 1_000_000
        print(f"[Laptop] Target: {target_mbps} Mbps | Achieved: {actual_mbps:.1f} Mbps "
              f"({total_sent / 1e6:.1f} MB in {elapsed:.1f}s)")

    except Exception as e:
        print(f"[Laptop] Connection error: {e}")
    finally:
        s.close()
        print(f"[Laptop] Finished {target_mbps} Mbps.")


def main():
    rate = START_RATE_MBPS
    while rate <= END_RATE_MBPS:
        send_traffic(rate)
        time.sleep(2)   # gap between steps
        rate += STEP_SIZE_MBPS
    print("\n[Laptop] Test complete.")


if __name__ == "__main__":
    main()