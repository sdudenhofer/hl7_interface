from datetime import timedelta

# How long files, messages and logs are kept. Shortening this deletes older data for good on the next start.
RETENTION = timedelta(days=30)
