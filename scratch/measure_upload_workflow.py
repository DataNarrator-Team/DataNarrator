import time
import os
import sys
sys.path.insert(0, os.path.abspath("."))
sys.path.insert(0, os.path.abspath("backend"))
import io
import pandas as pd
from backend.services.dataset_service import (
    read_dataset,
    read_saved_dataset,
    detect_duplicate_columns,
    analyze_duplicate_columns,
    find_invalid_columns,
    validate_data_format,
    get_column_names,
    detect_missing_values,
    calculate_missing_percentage,
    detect_invalid_column_formats,
    get_column_data_types,
    classify_columns,
    recommend_missing_value_strategy,
    detect_duplicate_rows,
)
from backend.services.ai_service import (
    get_dataset_context,
    build_column_recommendation_prompt,
    get_validated_ai_column_recommendation,
    generate_ai_quick_examples,
    generate_fallback_quick_examples,
)

target_file = r"backend/uploads/05ec0dde-7fd2-432a-8605-44caeabd8c19.csv"
file_size = os.path.getsize(target_file)
print(f"Target dataset: {target_file} ({file_size / 1024 / 1024:.2f} MB)")

# 1. Measure File Upload simulation (read bytes + write to temp file)
t0 = time.perf_counter()
with open(target_file, "rb") as f:
    content = f.read()
dest_temp = r"backend/uploads/temp_perf_test.csv"
with open(dest_temp, "wb") as f:
    f.write(content)
if os.path.exists(dest_temp):
    os.remove(dest_temp)
t_file_upload = time.perf_counter() - t0

# 2. Measure Dataset Parsing (read_dataset / pd.read_csv)
class MockFileStorage:
    def __init__(self, path):
        self.filename = os.path.basename(path)
        with open(path, "rb") as f:
            self._bytes = f.read()
        self.stream = io.BytesIO(self._bytes)
    def read(self, *args, **kwargs):
        return self.stream.read(*args, **kwargs)
    def seek(self, *args, **kwargs):
        return self.stream.seek(*args, **kwargs)

mock_file = MockFileStorage(target_file)
t0 = time.perf_counter()
df = read_dataset(mock_file)
t_parsing = time.perf_counter() - t0
print(f"Dataset shape: {df.shape[0]} rows, {df.shape[1]} columns")

# 3. Component measurements of Data Quality Inspection
# 3a. Duplicate Columns & Invalid Columns
t0 = time.perf_counter()
dup_cols = detect_duplicate_columns(df)
dup_analysis = analyze_duplicate_columns(df)
inv_cols = find_invalid_columns(df)
val_fmt = validate_data_format(df)
col_names = get_column_names(df)
t_col_meta = time.perf_counter() - t0

# 3b. Missing Value Detection & Percentage
t0 = time.perf_counter()
missing_res = detect_missing_values(df)
missing_pct = calculate_missing_percentage(df)
missing_recs = recommend_missing_value_strategy(df)
t_missing_detection = time.perf_counter() - t0

# 3c. Format Error Detection (detect_invalid_column_formats)
t0 = time.perf_counter()
format_errors_res = detect_invalid_column_formats(df)
t_format_error_detection = time.perf_counter() - t0

# 3d. Column Classification & Types
t0 = time.perf_counter()
data_types = get_column_data_types(df)
col_categories = classify_columns(df)
t_col_classification = time.perf_counter() - t0

t_total_inspection = t_col_meta + t_missing_detection + t_format_error_detection + t_col_classification

# 4. Duplicate Rows Detection (part of preview & quality)
t0 = time.perf_counter()
dup_rows = detect_duplicate_rows(df)
t_duplicate_detection = time.perf_counter() - t0

# 5. Dataset Preview Generation (preview_dataset simulation)
t0 = time.perf_counter()
# a) read saved dataset again
df_preview = read_saved_dataset(target_file)
# b) duplicate rows
dup_preview = detect_duplicate_rows(df_preview)
# c) missing values again
missing_preview = detect_missing_values(df_preview)
# d) json serialization (astype(object).where(notna, None).to_dict(orient='records'))
df_preview_clean = df_preview.astype(object).where(df_preview.notna(), None)
records = df_preview_clean.to_dict(orient="records")
t_preview_generation = time.perf_counter() - t0

# Breakdown of preview generation:
t0 = time.perf_counter()
read_saved_dataset(target_file)
t_preview_re_read = time.perf_counter() - t0

t0 = time.perf_counter()
df_preview.astype(object).where(df_preview.notna(), None).to_dict(orient="records")
t_preview_to_dict = time.perf_counter() - t0

# 6. AI Column Recommendations
t0 = time.perf_counter()
context = get_dataset_context(target_file)
prompt = build_column_recommendation_prompt(context)
t_ai_rec_prep = time.perf_counter() - t0

# We measure actual Gemini call or fallback if API key not available / rate limited
t0 = time.perf_counter()
try:
    rec = get_validated_ai_column_recommendation(prompt, context["columns"])
    t_ai_rec_call = time.perf_counter() - t0
    ai_rec_success = True
except Exception as e:
    t_ai_rec_call = time.perf_counter() - t0
    ai_rec_success = False

# 7. Quick Examples Generation
t0 = time.perf_counter()
try:
    ex, err = generate_ai_quick_examples(target_file)
    t_quick_ex_call = time.perf_counter() - t0
    quick_ex_ai_success = True
except Exception as e:
    t_quick_ex_call = time.perf_counter() - t0
    quick_ex_ai_success = False

t0 = time.perf_counter()
fallback_ex = generate_fallback_quick_examples(file_path=target_file)
t_quick_ex_fallback = time.perf_counter() - t0

print("\n" + "="*60)
print("EXECUTION TIME BREAKDOWN (9,994 rows x 21 columns)")
print("="*60)
print(f"1. File Upload (I/O & DB):              {t_file_upload*1000:8.2f} ms ({t_file_upload:.3f} s)")
print(f"2. Dataset Parsing (CSV Read):           {t_parsing*1000:8.2f} ms ({t_parsing:.3f} s)")
print(f"3. Data Quality Inspection Total:        {t_total_inspection*1000:8.2f} ms ({t_total_inspection:.3f} s)")
print(f"   - Column Meta & Validation:           {t_col_meta*1000:8.2f} ms")
print(f"   - Missing Value Detection:            {t_missing_detection*1000:8.2f} ms")
print(f"   - Format Error Detection:             {t_format_error_detection*1000:8.2f} ms ({t_format_error_detection:.3f} s)")
print(f"   - Column Classification & Types:      {t_col_classification*1000:8.2f} ms")
print(f"4. Duplicate Detection (Rows & Cols):    {t_duplicate_detection*1000:8.2f} ms ({t_duplicate_detection:.3f} s)")
print(f"5. Dataset Preview Generation:           {t_preview_generation*1000:8.2f} ms ({t_preview_generation:.3f} s)")
print(f"   - Repeated File Read from Disk:       {t_preview_re_read*1000:8.2f} ms")
print(f"   - to_dict(orient='records') JSON:     {t_preview_to_dict*1000:8.2f} ms")
print(f"6. AI Column Recommendations:            {t_ai_rec_call*1000:8.2f} ms ({t_ai_rec_call:.3f} s) [Success: {ai_rec_success}]")
print(f"7. Quick Examples (Gemini API):          {t_quick_ex_call*1000:8.2f} ms ({t_quick_ex_call:.3f} s) [Success: {quick_ex_ai_success}]")
print(f"   - Quick Examples (Rule Fallback):     {t_quick_ex_fallback*1000:8.2f} ms")
print("="*60)
