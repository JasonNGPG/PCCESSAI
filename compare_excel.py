import pandas as pd
import warnings
warnings.filterwarnings('ignore')

file1 = r'ESSmail\daily_summary_latest.xlsx'
file2 = r'ESSmail\daily_summary_test.xlsx'

xl1 = pd.ExcelFile(file1)
xl2 = pd.ExcelFile(file2)

sheets1 = set(xl1.sheet_names)
sheets2 = set(xl2.sheet_names)

print('=== 文件1 Sheet列表 ===')
print(xl1.sheet_names)
print()
print('=== 文件2 Sheet列表 ===')
print(xl2.sheet_names)
print()

# Sheet差异
only_in_1 = sheets1 - sheets2
only_in_2 = sheets2 - sheets1
if only_in_1:
    print(f'[!] 仅文件1有的Sheet: {only_in_1}')
if only_in_2:
    print(f'[!] 仅文件2有的Sheet: {only_in_2}')

# 逐Sheet比较
common_sheets = sheets1 & sheets2
total_diffs = 0

for sheet in xl1.sheet_names:
    if sheet not in sheets2:
        continue
    df1 = pd.read_excel(file1, sheet_name=sheet, header=None, dtype=str)
    df2 = pd.read_excel(file2, sheet_name=sheet, header=None, dtype=str)

    df1 = df1.fillna('')
    df2 = df2.fillna('')

    if df1.shape != df2.shape:
        print(f'\n[Sheet: {sheet}] 行列数不同: 文件1={df1.shape}, 文件2={df2.shape}')
        # 对齐比较
        max_rows = max(df1.shape[0], df2.shape[0])
        max_cols = max(df1.shape[1], df2.shape[1])
        df1 = df1.reindex(index=range(max_rows), columns=range(max_cols), fill_value='')
        df2 = df2.reindex(index=range(max_rows), columns=range(max_cols), fill_value='')

    diff_mask = df1 != df2
    diff_count = diff_mask.values.sum()
    total_diffs += diff_count

    if diff_count == 0:
        print(f'[Sheet: {sheet}] 无差异 ✓')
    else:
        print(f'\n[Sheet: {sheet}] 共有 {diff_count} 处差异:')
        rows, cols = diff_mask.values.nonzero()
        shown = 0
        for r, c in zip(rows, cols):
            v1 = df1.iat[r, c]
            v2 = df2.iat[r, c]
            print(f'  行{r+1} 列{c+1}: 文件1=[{v1}]  文件2=[{v2}]')
            shown += 1
            if shown >= 50:
                print(f'  ... (仅显示前50处，共{diff_count}处)')
                break

print()
print(f'=== 总计差异单元格数: {total_diffs} ===')
