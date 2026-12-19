import socket
import time

PI_IP = "10.42.0.1"  # <--- CHANGE THIS TO YOUR PI'S HOTSPOT IP
PORT = 5000
CHUNK_SIZE = 1024 * 1024 * 10 # 1MB

def send_traffic():
    print(f"[Gen] Connecting to {PI_IP}:{PORT}...")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((PI_IP, PORT))
    
    data = b'X' * CHUNK_SIZE
    print("[Gen] Sending data...")
    
    try:
        while True:
            s.sendall(data)
    except KeyboardInterrupt:
        print("\n[Gen] Stopped.")
    finally:
        s.close()

if __name__ == "__main__":
    send_traffic()