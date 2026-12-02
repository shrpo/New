#!/bin/bash
# SHRP Core - Verification Script
# Runs full verification suite

set -euo pipefail

echo "=== SHRP Core Verification Suite ==="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

FAILED=0

run_check() {
    local name="$1"
    shift
    echo -e "${YELLOW}Running: $name${NC}"
    if "$@"; then
        echo -e "${GREEN}âœ“ $name passed${NC}"
    else
        echo -e "${RED}âœ— $name failed${NC}"
        FAILED=1
    fi
    echo ""
}

# 1. Type Checking
run_check "Type Checking (mypy)" mypy src/

# 2. Linting
run_check "Linting (ruff)" ruff check src/ tests/

# 3. Format Check
run_check "Format Check (ruff format)" ruff format --check src/ tests/

# 4. Unit Tests
run_check "Unit Tests" pytest tests/unit -v --tb=short

# 5. Integration Tests
run_check "Integration Tests" pytest tests/integration -v --tb=short

# 6. Contract Tests
run_check "Contract Tests" pytest tests/contract -v --tb=short

# 7. Coverage
if python -c "import torch" 2>/dev/null; then
    TORCH_AVAILABLE=1
else
    TORCH_AVAILABLE=0
fi
if [ "$TORCH_AVAILABLE" -eq 1 ]; then
    run_check "Coverage (â‰¥90%)" pytest --cov=src/shrp --cov-report=term-missing --cov-fail-under=90
else
    run_check "Coverage (â‰¥90%)" pytest --cov=src/shrp --cov-report=term-missing --cov-fail-under=90 --cov-config=.coveragerc-no-torch
fi

# 8. Documentation Check
run_check "Documentation Check" test -f docs/ARCHITECTURE.md -a -f docs/EXECUTION_ENGINE.md -a -f docs/MEMORY_MANAGER.md -a -f docs/MODULE_MANAGER.md -a -f docs/TASK_MANAGER.md -a -f docs/API_REFERENCE.md

# 9. Test Count Integrity
check_test_count() {
    local n
    n=$(pytest --collect-only -q 2>/dev/null | grep -oE '[0-9]+ tests? collected' | grep -oE '^[0-9]+' | tail -1 | tr -d '\r')
    [ "${n:-0}" -gt 0 ]
}
run_check "Test Count Integrity" check_test_count

echo "=== Verification Complete ==="
if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}All checks passed!${NC}"
    exit 0
else
    echo -e "${RED}Some checks failed!${NC}"
    exit 1
fi