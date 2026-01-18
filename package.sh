#!/bin/bash
# 打包脚本 - 排除 venv 目录

# 获取脚本所在目录的父目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARENT_DIR="$(dirname "$SCRIPT_DIR")"
PROJECT_NAME="$(basename "$SCRIPT_DIR")"

# 切换到父目录
cd "$PARENT_DIR" || exit 1

# 打包，排除 venv 目录和其他常见的不需要打包的文件
tar -czvf "${PROJECT_NAME}.tar.gz" \
    --exclude="${PROJECT_NAME}/venv" \
    --exclude="${PROJECT_NAME}/__pycache__" \
    --exclude="${PROJECT_NAME}/.git" \
    --exclude="${PROJECT_NAME}/.DS_Store" \
    --exclude="${PROJECT_NAME}/*.pyc" \
    --exclude="${PROJECT_NAME}/*.pyo" \
    --exclude="${PROJECT_NAME}/*.tar.gz" \
    "$PROJECT_NAME"

echo ""
echo "✅ 打包完成: ${PARENT_DIR}/${PROJECT_NAME}.tar.gz"
echo "📦 已排除: venv, __pycache__, .git 等目录"

