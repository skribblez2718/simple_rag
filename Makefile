# simple_rag — single-command dev entry points
#
# Usage:
#   make install   # one-time: install backend (.venv) + frontend (bun install)
#   make dev       # start backend + frontend in one process (Ctrl-C to stop)
#   make dev-be    # start backend only
#   make dev-fe    # start frontend only
#   make check     # exit 0 if both services respond, 1 otherwise
#   make test      # run all test suites (pytest + vitest + tsc)
#   make test-quick # pytest unit + vitest only (skip integration)
#   make stop      # kill any leftover dev processes from this project
#   make clean     # remove .run-logs/ and __pycache__ junk
#   make help      # show this list
#
# All targets are thin wrappers around scripts/dev.sh and scripts/test.sh.
# If you don't have GNU make, invoke the scripts directly:
#   ./scripts/dev.sh
#   ./scripts/test.sh

SHELL := /usr/bin/env bash
PROJECT_ROOT := $(shell pwd)

.DEFAULT_GOAL := help

.PHONY: help install dev dev-be dev-fe check test test-quick stop clean

help:
	@echo "simple_rag make targets:"
	@echo "  make install      install backend (.venv) + frontend (bun install)"
	@echo "  make dev          start backend + frontend in one process"
	@echo "  make dev-be       start backend only (foreground)"
	@echo "  make dev-fe       start frontend only (foreground)"
	@echo "  make check        exit 0 if both services respond"
	@echo "  make test         run all test suites"
	@echo "  make test-quick   run unit tests only (skip integration)"
	@echo "  make stop         kill leftover uvicorn + vite processes from this project"
	@echo "  make clean        remove .run-logs/ and Python __pycache__"
	@echo "  make help         show this list"

install:
	@if [[ ! -d .venv ]]; then \
	  echo "[install] creating .venv…"; \
	  python3 -m venv .venv; \
	fi
	@echo "[install] installing backend deps…"
	.venv/bin/pip install -e ".[dev]"
	@if [[ ! -d frontend/node_modules ]]; then \
	  echo "[install] installing frontend deps…"; \
	  (cd frontend && bun install); \
	else \
	  echo "[install] frontend deps already installed (frontend/node_modules present)"; \
	fi
	@echo "[install] done. Run 'make dev' to start."

dev:
	@./scripts/dev.sh

dev-be:
	@./scripts/dev.sh backend

dev-fe:
	@./scripts/dev.sh frontend

check:
	@./scripts/dev.sh --check

test:
	@./scripts/test.sh

test-quick:
	@./scripts/test.sh all --quick

# Kill any processes we know belong to this project. Best-effort;
# ignores "no such process" errors.
stop:
	@echo "[stop] killing any uvicorn / vite processes for this project…"
	@-pkill -f "uvicorn app.main:app" 2>/dev/null || true
	@-pkill -f "vite"                 2>/dev/null || true
	@echo "[stop] done."

clean:
	@echo "[clean] removing .run-logs/ and Python cache…"
	@rm -rf .run-logs
	@find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name '.pytest_cache' -prune -exec rm -rf {} + 2>/dev/null || true
	@echo "[clean] done."
