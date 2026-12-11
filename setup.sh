#!/bin/bash

# SpendSmart - Setup Script
# Run this once to install all dependencies

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  SpendSmart - Setup${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Non-interactive shells do not load NVM automatically.
if ! command -v npm &> /dev/null && [ -s "$HOME/.nvm/nvm.sh" ]; then
    source "$HOME/.nvm/nvm.sh"
fi

# Check prerequisites
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}Error: python3 not installed${NC}"
    exit 1
fi

if ! command -v npm &> /dev/null; then
    echo -e "${RED}Error: npm not installed${NC}"
    exit 1
fi

echo -e "${YELLOW}Setting up Backend...${NC}"
echo "----------------------------------------"

cd "$SCRIPT_DIR/backend"

# Use a fresh local environment; copied legacy venv directories are not portable.
if [ ! -x ".venv/bin/python" ]; then
    echo -e "${BLUE}Creating Python virtual environment...${NC}"
    python3 -m venv .venv
fi

echo -e "${BLUE}Installing Python dependencies...${NC}"
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check

# Check .env
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}Warning: .env file not found${NC}"
    echo -e "${YELLOW}Create backend/.env with your database config${NC}"
fi

echo -e "${GREEN}✓ Backend setup complete${NC}"
echo ""

echo -e "${YELLOW}Setting up Frontend...${NC}"
echo "----------------------------------------"

cd "$SCRIPT_DIR/frontend"

npm ci

echo -e "${GREEN}✓ Frontend setup complete${NC}"
echo ""

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Setup Complete!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "Run ${YELLOW}./start.sh${NC} to start the servers"
echo ""
