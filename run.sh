#!/usr/bin/env bash
export FLINT_TARGET="${FLINT_TARGET:-cardputer}"
exec /usr/share/flint/.venv/bin/python -m flint "$@"
