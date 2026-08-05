#!/usr/bin/env bash
set -e

echo "===================================================="
echo "Initializing RootGuard Enterprise Development Environment"
echo "===================================================="

# Check Docker installation
if ! command -v docker &> /dev/null; then
    echo "Error: Docker is not installed or not in PATH."
    exit 1
fi

echo "[1/3] Building and starting Docker services..."
docker compose -f deployment/docker-compose.yml up --build -d

echo "[2/3] Checking container status..."
docker compose -f deployment/docker-compose.yml ps

echo "[3/3] Environment successfully initialized!"
echo "----------------------------------------------------"
echo "Web Frontend:     http://localhost:3000"
echo "FastAPI Docs:     http://localhost:8000/docs"
echo "Nginx Gateway:    http://localhost:80"
echo "===================================================="
