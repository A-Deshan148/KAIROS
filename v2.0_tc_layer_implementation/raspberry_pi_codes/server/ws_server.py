import asyncio
import websockets
import json
import os

JSON_FILE = "/home/projectpi/network_state_ui.json"
HOST = "0.0.0.0"
PORT = 8765

# Keep track of connected clients
connected_clients = set()

async def broadcast(message):
    """Send a message to all connected clients."""
    if connected_clients:
        # Gather all send tasks to run them concurrently
        await asyncio.gather(*[client.send(message) for client in connected_clients], return_exceptions=True)

async def file_watcher():
    """Watches the JSON file for changes and broadcasts them."""
    last_modified = 0
    while True:
        try:
            if os.path.exists(JSON_FILE):
                current_modified = os.path.getmtime(JSON_FILE)
                if current_modified > last_modified:
                    last_modified = current_modified
                    with open(JSON_FILE, "r") as f:
                        data = json.load(f)
                    
                    message = json.dumps(data)
                    await broadcast(message)
                    print(f"[WS] Pushed update to {len(connected_clients)} clients.")
        except Exception as e:
            print(f"[WS] Error reading file: {e}")
        
        await asyncio.sleep(1) # Check every 1 second

async def handler(websocket, path=None):
    """Handles new client connections."""
    connected_clients.add(websocket)
    print(f"[WS] New client connected. Total: {len(connected_clients)}")
    
    # Immediately send the current state to the new client
    try:
        if os.path.exists(JSON_FILE):
            with open(JSON_FILE, "r") as f:
                await websocket.send(json.dumps(json.load(f)))
    except Exception:
        pass
        
    try:
        # Keep the connection alive until the client disconnects
        await websocket.wait_closed()
    finally:
        connected_clients.remove(websocket)
        print(f"[WS] Client disconnected. Total: {len(connected_clients)}")

async def main():
    print(f"[WS] Starting WebSocket server on {HOST}:{PORT}")
    # Start the file watcher in the background
    asyncio.create_task(file_watcher())
    
    # Start the WebSocket server
    async with websockets.serve(handler, HOST, PORT):
        await asyncio.Future()  # Run forever

if __name__ == "__main__":
    asyncio.run(main())