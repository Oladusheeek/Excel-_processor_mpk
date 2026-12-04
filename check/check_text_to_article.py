from core.normalizer import canonical_code_key
from core.parser import parse_row

samples = [
    "31.01-2103-01 Вал шлицевой",
    "31.01-2196 Втулка шлицевая главного привода КЗС-10.12 (3101-2196,31.01.2196) ГСМ",
    "31.01-2199 Амортизатор 812,1218 (31.01.2199)(3101-2199)",
]

for i, s in enumerate(samples, start=1):
    r = parse_row(row_index=i, source_row=i, raw_text=s)
    print("TEXT:", s)
    print("  codes:", [(c.display, c.normalized, c.is_alternative) for c in r.codes])
    print("  keys :", [canonical_code_key(c.normalized or c.display) for c in r.codes])