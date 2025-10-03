from pyspark.sql import functions as F, Window
from pyspark.sql.types import DoubleType





# register macros/UDFs
def register(session):
    session.udf.register("mask_iban_last4", lambda s: None if s is None else ("*" * (len(s) - 4) + s[-4:]))
    session.udf.register("asof_business_date",
                         lambda: F.current_date().cast("string"))  # spark sql udf wrapper not needed w/ expr

    # windowed moving average via SQL macro = use a temp view backed by function:
    def mavg_amount(df, id_col, days=30):
        w = Window.partitionBy(id_col).rowsBetween(-days, 0)
        return F.avg(F.col("amount")).over(w)

    session.udf.register("mavg_amount", lambda account_hid, days: 0.0, DoubleType())
    # If you need SQL-level macro, you can precompute in a temp aggregation or use Spark SQL Utils.
