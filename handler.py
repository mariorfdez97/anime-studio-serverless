"""Root entry point for RunPod's queue worker discovery and container startup."""
import runpod

from serverless.handler import handler

if __name__ == '__main__':
    runpod.serverless.start({'handler': handler, 'concurrency_modifier': lambda current: 1})
