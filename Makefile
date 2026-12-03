PY ?= python3

.PHONY: setup demo test mcp prefetch offline

setup:            ## create venv and install everything
	$(PY) -m venv .venv && . .venv/bin/activate && pip install -U pip && pip install -e ".[all]"

prefetch:         ## pull live data into .cache before the event (run at home, on good Wi-Fi)
	nbd prefetch

demo:             ## run all six company demos, write results to out/
	nbd demo all

offline:          ## same as demo but never touches the network
	NBD_OFFLINE=1 nbd demo all

test:
	pytest

mcp:              ## start the MCP server on stdio (for Claude Desktop / Claude Code)
	nbd-mcp
