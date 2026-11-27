#!/bin/bash
# SHRP Core - Snapshot Creation Script
# Creates versioned snapshot of current state

set -euo pipefail

STAGE="${1:-manual}"
TIMESTAMP=$(date +"%Y%m%d-%H%M%S")
SNAPSHOT_DIR="snapshots"
SNAPSHOT_NAME="v0.4.6-stage-${STAGE}-${TIMESTAMP}.zip"

echo "=== Creating Snapshot: $SNAPSHOT_NAME ==="

# Ensure snapshots directory exists
mkdir -p "$SNAPSHOT_DIR"

# Get git status
echo "Git status:"
git status --short

# Get current commit
COMMIT=$(git rev-parse --short HEAD)
echo "Current commit: $COMMIT"

# Get test count
TEST_COUNT=$(pytest --collect-only -q 2>/dev/null | tail -1)
echo "Test count: $TEST_COUNT"

# Create snapshot with metadata
cat > "$SNAPSHOT_DIR/snapshot-info.txt" <<EOF
Snapshot: $SNAPSHOT_NAME
Stage: $STAGE
Timestamp: $TIMESTAMP
Commit: $COMMIT
Test Count: $TEST_COUNT
Branch: $(git branch --show-current)
EOF

# Create zip excluding snapshots dir and __pycache__
zip -r "$SNAPSHOT_DIR/$SNAPSHOT_NAME" \
    src/ tests/ docs/ scripts/ pyproject.toml README.md CHANGELOG.md \
    -x "*/__pycache__/*" "*/.pytest_cache/*" "snapshots/*" ".git/*" \
    2>/dev/null

echo "Snapshot created: $SNAPSHOT_DIR/$SNAPSHOT_NAME"
ls -lh "$SNAPSHOT_DIR/$SNAPSHOT_NAME"

# Also save git diff for reference
git diff HEAD > "$SNAPSHOT_DIR/${SNAPSHOT_NAME%.zip}.diff" 2>/dev/null || true