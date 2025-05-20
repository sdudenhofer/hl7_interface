import dagster as dg
import polars as pl
import duckdb

file = "data/hl7-testdata-575.txt"

DUCKDB_PATH = 'data/hl7data.duckdb'
TABLE = 'hl7data'

@dg.asset
def hl7_test_pipeline(context: dg.AssetExecutionContext):
    """Process the HL7 data from the previous file <main.py>"""
    context.log.info('loading hl7 data')
    df = pl.read_csv(file, separator="||")
    df = pl.DataFrame(df)
    return df

@dg.asset(deps[hl7_test_pipeline])
def write_database(context: dg.AssetExecutionContext):
    """Writing into duckdb database for local processing"""
    duckdb.sql(f"CREATE TABLE {TABLE} AS SELECT * FROM {df}")
