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
if [ ! -d "$SCRIPT_DIR/backend/venv" ]; then
    echo -e "${RED}Error: Virtual environment not found!${NC}"
    echo -e "${YELLOW}Run ./setup.sh first to set up the project${NC}"
    exit 1
fi

# Check if node_modules exists
if [ ! -d "$SCRIPT_DIR/frontend/node_modules" ]; then
    echo -e "${RED}Error: node_modules not found!${NC}"
    echo -e "${YELLOW}Run ./setup.sh first to set up the project${NC}"
    exit 1
fi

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
venv/bin/python -m flask --app app run --host 127.0.0.1 &
BACKEND_PID=$!

cd "$SCRIPT_DIR/frontend"
echo "Starting frontend at http://localhost:5173"
node node_modules/vite/bin/vite.js --strictPort &
FRONTEND_PID=$!

wait -n "$BACKEND_PID" "$FRONTEND_PID"
status=$?
if [ "$status" -ne 0 ]; then
    echo "A SpendSmart server exited with status $status." >&2
fi
exit "$status"
