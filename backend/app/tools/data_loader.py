import os
from typing import List, Optional
import pandas as pd

SUPPORTED_DATA_EXTENSIONS = {".csv", ".parquet"}


def load_dataframe(
    path: str,
    usecols: Optional[List[str]] = None,
    nrows: Optional[int] = None,
) -> pd.DataFrame:
    """
    Shared, laptop-safe CSV/Parquet loader for Agents 1-8.
    Validates file existence, non-empty size, supported extension (.csv/.parquet),
    and raises descriptive errors on empty, corrupted, or unsupported files.
    """
    if not path or not isinstance(path, str):
        raise ValueError("Dataset path must be a non-empty string.")

    if not os.path.exists(path):
        raise FileNotFoundError(f"Dataset file not found: {path}")

    _, ext = os.path.splitext(path.lower())
    if ext not in SUPPORTED_DATA_EXTENSIONS:
        raise ValueError(
            f"Unsupported dataset format '{ext or 'none'}'. Supported formats: .csv, .parquet."
        )

    if os.path.getsize(path) == 0:
        raise ValueError(f"Dataset file is empty: {path}")

    if ext == ".csv":
        try:
            df = pd.read_csv(path, low_memory=False, usecols=usecols, nrows=nrows)
        except pd.errors.EmptyDataError as e:
            raise ValueError(f"CSV dataset is empty or has no header: {path}") from e
        except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as e:
            raise ValueError(f"Corrupted or malformed CSV dataset '{path}': {e}") from e
        if len(df.columns) == 0:
            raise ValueError(f"CSV dataset contains no columns: {path}")
        return df

    # .parquet
    try:
        df = pd.read_parquet(path, columns=usecols)
        if nrows is not None:
            return df.iloc[:nrows]
        return df
    except ImportError:
        try:
            import polars as pl
            pl_df = pl.read_parquet(path, columns=usecols, n_rows=nrows)
            try:
                return pl_df.to_pandas()
            except Exception:
                cols_data = {}
                for col in pl_df.columns:
                    try:
                        cols_data[col] = pl_df[col].to_numpy()
                    except Exception:
                        cols_data[col] = pl_df[col].to_list()
                return pd.DataFrame(cols_data)
        except Exception as e:
            raise ValueError(f"Corrupted or unreadable Parquet dataset '{path}': {e}") from e
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable Parquet dataset '{path}': {e}") from e
