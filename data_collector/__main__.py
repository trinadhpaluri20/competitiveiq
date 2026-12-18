"""CLI entry point for running Stage 2 public source data collection."""

from data_collector.pipeline import run_live_collection

if __name__ == "__main__":
    run_live_collection()
