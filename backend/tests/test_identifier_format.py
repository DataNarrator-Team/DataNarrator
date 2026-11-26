import os
import sys
import unittest
import pandas as pd
import numpy as np
import io
import csv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from services.dataset_service import (
    infer_column_data_type,
    detect_column_format_errors,
    detect_invalid_column_formats,
    detect_missing_values,
    is_identifier_column,
    check_identifier_name,
    check_numeric_measurement_name,
    is_valid_identifier_value,
    get_identifier_dtypes_for_csv,
    read_saved_dataset,
)


class TestIdentifierFormatErrors(unittest.TestCase):
    """
    Test suite for identifier format error detection and distinguishing
    identifiers from numeric measurements.
    """

    def test_a_customer_id_leading_zeros(self):
        """
        Test A: Customer_ID with '00123', '00456', '00789'
        - Must be classified as identifier
        - Must have 0 format errors
        - Leading zeros must be preserved as strings
        """
        df = pd.DataFrame({"Customer_ID": ["00123", "00456", "00789"]})
        col_type = infer_column_data_type(df["Customer_ID"], column_name="Customer_ID")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Customer_ID"], col_type, column_name="Customer_ID"
        )
        self.assertEqual(format_errors, 0)

        # Full dataframe inspection
        report = detect_invalid_column_formats(df)
        self.assertEqual(report["total"], 0)
        self.assertEqual(report["column_types"]["Customer_ID (column 1)"], "identifier")

        # Values preserved with leading zeros
        for val in df["Customer_ID"]:
            self.assertTrue(str(val).startswith("00"))
            self.assertEqual(len(str(val)), 5)

    def test_b_order_id_alphanumeric(self):
        """
        Test B: Order_ID with 'ORD001', 'ORD002', 'ORD003'
        - Must be classified as identifier
        - Must have 0 format errors (alphanumeric characters allowed)
        """
        df = pd.DataFrame({"Order_ID": ["ORD001", "ORD002", "ORD003"]})
        col_type = infer_column_data_type(df["Order_ID"], column_name="Order_ID")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Order_ID"], col_type, column_name="Order_ID"
        )
        self.assertEqual(format_errors, 0)

        report = detect_invalid_column_formats(df)
        self.assertEqual(report["total"], 0)

    def test_c_salary_numeric_measurement_with_invalid(self):
        """
        Test C: Salary with 5000, 6000, 'invalid', 7000
        - Must be classified as numeric measurement, NOT identifier
        - 'invalid' must be detected as a format error (count = 1)
        """
        df = pd.DataFrame({"Salary": ["5000", "6000", "invalid", "7000"]})
        self.assertTrue(check_numeric_measurement_name("Salary"))
        self.assertFalse(check_identifier_name("Salary"))
        self.assertFalse(is_identifier_column(df["Salary"], column_name="Salary"))

        col_type = infer_column_data_type(df["Salary"], column_name="Salary")
        self.assertEqual(col_type, "numeric")

        format_errors = detect_column_format_errors(
            df["Salary"], col_type, column_name="Salary"
        )
        self.assertEqual(format_errors, 1)

        report = detect_invalid_column_formats(df)
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["columns"].get("Salary (column 1)"), 1)

    def test_d_customer_id_with_missing_value_unknown(self):
        """
        Test D: Customer_ID with '00123', 'unknown', '00456'
        - 'unknown' must be detected as a missing value, NOT a format error
        - Format error count must be 0
        - Missing value count must be 1
        """
        df = pd.DataFrame({"Customer_ID": ["00123", "unknown", "00456"]})
        col_type = infer_column_data_type(df["Customer_ID"], column_name="Customer_ID")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Customer_ID"], col_type, column_name="Customer_ID"
        )
        self.assertEqual(format_errors, 0)

        missing_report = detect_missing_values(df)
        self.assertEqual(missing_report["columns"]["Customer_ID (column 1)"], 1)

        report = detect_invalid_column_formats(df)
        self.assertEqual(report["total"], 0)

    def test_e_product_code_mixed_formats(self):
        """
        Test E: Product_Code with '00123', 'A00124', 'B-125'
        - Must be classified as identifier
        - Mixed formats (digits with leading zeros, alphanumeric, hyphenated) allowed
        - Must have 0 format errors
        """
        df = pd.DataFrame({"Product_Code": ["00123", "A00124", "B-125"]})
        col_type = infer_column_data_type(df["Product_Code"], column_name="Product_Code")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Product_Code"], col_type, column_name="Product_Code"
        )
        self.assertEqual(format_errors, 0)

        report = detect_invalid_column_formats(df)
        self.assertEqual(report["total"], 0)

    def test_f_price_numerical_measurement(self):
        """
        Test F: Price with 10.5, 20.75, 30.25
        - Must be classified as numeric measurement, NOT identifier
        - Must have 0 format errors
        """
        df = pd.DataFrame({"Price": [10.5, 20.75, 30.25]})
        self.assertTrue(check_numeric_measurement_name("Price"))
        self.assertFalse(check_identifier_name("Price"))
        self.assertFalse(is_identifier_column(df["Price"], column_name="Price"))

        col_type = infer_column_data_type(df["Price"], column_name="Price")
        self.assertEqual(col_type, "numeric")

        format_errors = detect_column_format_errors(
            df["Price"], col_type, column_name="Price"
        )
        self.assertEqual(format_errors, 0)

    def test_corrupted_tokens_in_identifier_column(self):
        """
        Verify that genuine data quality issues in identifier columns are STILL detected:
        - #VALUE! is a corrupted token -> format error
        - ??? is pure symbol junk -> format error
        """
        df = pd.DataFrame({"Product_Code": ["P-100", "#VALUE!", "???", "P-200"]})
        col_type = infer_column_data_type(df["Product_Code"], column_name="Product_Code")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Product_Code"], col_type, column_name="Product_Code"
        )
        self.assertEqual(format_errors, 2)

    def test_phone_column_letters_are_invalid(self):
        """
        For columns that represent phone numbers specifically:
        - Alphabetic letters (e.g. '0501234abc') are format errors
        - Standard local and international phone formats are valid
        """
        df = pd.DataFrame({"Phone": ["0501234567", "0501234abc", "+966501234567"]})
        col_type = infer_column_data_type(df["Phone"], column_name="Phone")
        self.assertEqual(col_type, "identifier")

        format_errors = detect_column_format_errors(
            df["Phone"], col_type, column_name="Phone"
        )
        self.assertEqual(format_errors, 1)

    def test_csv_read_preserves_leading_zeros(self):
        """
        Verify that get_identifier_dtypes_for_csv identifies identifier columns
        so that pd.read_csv does not strip leading zeros.
        """
        csv_data = "Customer_ID,Salary\n00123,5000\n00456,6000\n"
        reader = csv.reader(io.StringIO(csv_data))
        headers = next(reader)
        sample_rows = list(reader)

        dtypes = get_identifier_dtypes_for_csv(headers, sample_rows)
        self.assertIn("Customer_ID", dtypes)
        self.assertEqual(dtypes["Customer_ID"], str)
        self.assertNotIn("Salary", dtypes)

        df = pd.read_csv(io.StringIO(csv_data), dtype=dtypes)
        self.assertEqual(df["Customer_ID"].iloc[0], "00123")
        self.assertEqual(df["Customer_ID"].iloc[1], "00456")


if __name__ == "__main__":
    unittest.main()
