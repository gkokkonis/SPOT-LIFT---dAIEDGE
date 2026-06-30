#!/bin/bash

# Activate the virtual environment
source "$(dirname "$0")/venv/bin/activate"

echo "================================"
echo "       Script Launcher"
echo "================================"
echo

# Scan tools folder for .py files and build menu
COUNT=0
declare -a SCRIPTS

for f in "$(dirname "$0")/tools/"*.py; do
    [ -f "$f" ] || continue
    COUNT=$((COUNT + 1))
    SCRIPTS[$COUNT]="$f"
    echo "  [$COUNT] $(basename "${f%.py}")"
done

if [ "$COUNT" -eq 0 ]; then
    echo "No Python scripts found in tools folder."
    read -r -p "Press Enter to exit..."
    exit 1
fi

echo
read -r -p "Enter number and press Enter: " CHOICE

# Validate choice
if [[ -z "$CHOICE" || ! "$CHOICE" =~ ^[0-9]+$ || "$CHOICE" -lt 1 || "$CHOICE" -gt "$COUNT" ]]; then
    echo "Invalid selection."
    echo
    read -r -p "Press Enter to exit..."
    exit 1
fi

# Run the selected script
SELECTED="${SCRIPTS[$CHOICE]}"
echo
echo "Running $(basename "${SELECTED%.py}")..."
echo
python "$SELECTED"

echo
read -r -p "Press Enter to exit..."