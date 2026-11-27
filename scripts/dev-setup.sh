#!/bin/bash
# SHRP Core - Development Setup Script

set -euo pipefail

echo "=== SHRP Core Development Setup ==="

# Check Python version
PYTHON_VERSION=$(python --version 2>&1 | cut -d' ' -f2)
REQUIRED_VERSION="3.11"

echo "Python version: $PYTHON_VERSION"

# Create virtual environment if not exists
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python -m venv .venv
fi

# Activate virtual environment
source .venv/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install package in development mode with dev dependencies
echo "Installing dependencies..."
pip install -e ".[dev]"

# Install pre-commit hooks
echo "Installing pre-commit hooks..."
pre-commit install

# Run initial verification
echo "Running initial verification..."
./scripts/verify.sh

echo ""
echo "=== Development setup complete! ==="
echo ""
echo "To activate the environment:"
echo "  source .venv/bin/activate"
echo ""
echo "To run tests:"
echo "  pytest tests/ -v"
echo ""
echo "To run verification:"
echo "  ./scripts/verify.sh"
echo ""
echo "To create snapshot:"
echo "  ./scripts/snapshot.sh <stage-name>"