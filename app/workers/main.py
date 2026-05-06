from app.workers.tasks import run_etl_pipeline


if __name__ == "__main__":
    # Jalankan langsung sebagai task (untuk manual trigger atau testing)
    result = run_etl_pipeline.apply_async()
    print(f"Task ID: {result.id}")
    print(f"Result: {result.get(timeout=300)}")