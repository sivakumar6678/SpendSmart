#!/bin/bash

# SpendSmart - Quick Start Script
# Just runs the apps (assumes setup is already done)
# For first-time setup, run ./setup.sh instead

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  SpendSmart - Starting Servers${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# VS Code can inject an incompatible npm prefix. Clear it before NVM activation.
unset NPM_CONFIG_PREFIX
if [ -s "$HOME/.nvm/nvm.sh" ]; then
    source "$HOME/.nvm/nvm.sh"
    nvm use 24.22.2 >/dev/null 2>&1 || nvm use >/dev/null 2>&1 || true
fi

# Check prerequisites
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}Error: python3 not found${NC}"
    exit 1
fi

if ! command -v npm &> /dev/null; then
    echo -e "${RED}Error: npm not found${NC}"
    exit 1
fi

# Check if venv exists
if [ ! -x "$SCRIPT_DIR/backend/.venv/bin/python" ]; then
    echo -e "${RED}Error: Virtual environment not found!${NC}"
    echo -e "${YELLOW}Run ./setup.sh first to set up the project${NC}"
    exit 1
fi

# Check if node_modules exists
if [ ! -x "$SCRIPT_DIR/frontend/node_modules/.bin/vite" ]; then
    echo -e "${RED}Error: node_modules not found!${NC}"
    echo -e "${YELLOW}Run ./setup.sh first to set up the project${NC}"
    exit 1
fi

# Clean stale processes owned by this project before starting again.
for process in \
    "$SCRIPT_DIR/frontend/node_modules/.bin/vite" \
    "$SCRIPT_DIR/backend/.venv/bin/python -m flask --app app run"; do
    pkill -TERM -f "$process" 2>/dev/null || true
done

sleep 0.3

# Stop the remaining server when either process exits.
cleanup() {
    if [ -n "${BACKEND_PID:-}" ]; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
    if [ -n "${FRONTEND_PID:-}" ]; then
        kill "$FRONTEND_PID" 2>/dev/null || true
    fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cd "$SCRIPT_DIR/backend"
echo "Starting backend at http://127.0.0.1:5000"
FLASK_DEBUG=0 .venv/bin/python -m flask --app app run --host 127.0.0.1 --no-reload &
BACKEND_PID=$!

cd "$SCRIPT_DIR/frontend"
echo "Starting frontend at http://localhost:5173"
./node_modules/.bin/vite --strictPort &
FRONTEND_PID=$!

wait -n "$BACKEND_PID" "$FRONTEND_PID"
status=$?
if [ "$status" -ne 0 ]; then
    echo "A SpendSmart server exited with status $status." >&2
fi
exit "$status"
