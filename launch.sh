#!/bin/bash
cd /home/pejtele/Projects/Berean
source venv/bin/activate

# Start server in background
berean serve &
SERVER_PID=$!

# Wait for server to be ready, then open browser
sleep 2
xdg-open http://localhost:8000

# Keep running until server exits
wait $SERVER_PID
