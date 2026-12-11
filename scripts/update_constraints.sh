#!/bin/sh
# Пересобирает constraints.txt из текущего .venv (после осознанного обновления пакетов).
# Пример: .venv/bin/pip install "fastapi==X.Y.Z" && scripts/update_constraints.sh
set -eu
{
  echo "# Фиксированные версии всех Python-зависимостей (включая транзитивные)."
  echo "# Использование: pip install -c constraints.txt '.[dev]'."
  echo "# Обновление: scripts/update_constraints.sh"
  .venv/bin/python -m pip freeze --exclude-editable | grep -vi '^telegram-interview-app'
} > constraints.txt
echo "constraints.txt: $(grep -vc '^#' constraints.txt) пакетов"
