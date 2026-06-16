"""Example transform: clean raw transaction data.

Receives a Parquet file of raw transactions, drops nulls and negative amounts,
and writes cleaned output as a new Parquet artifact.
"""
from pipeforge_sdk import emit_metric, get_logger, read_parquet, write_parquet

log = get_logger(__name__)


def transform(inputs: dict[str, str]) -> dict[str, str]:
    df = read_parquet(inputs["raw_transactions"])
    log.info("loaded input", extra={"row_count": len(df)})

    before = len(df)
    df = df.dropna(subset=["amount", "user_id"])
    df = df[df["amount"] > 0]
    after = len(df)

    dropped = before - after
    log.info("cleaning complete", extra={"dropped_rows": dropped, "remaining_rows": after})
    emit_metric("dropped_rows", dropped)
    emit_metric("output_row_count", after)

    out_ref = write_parquet(df, "cleaned_transactions")
    return {"cleaned": out_ref}
