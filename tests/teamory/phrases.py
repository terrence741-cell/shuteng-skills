"""One thousand distinct, synthetic delivery corrections in 100 windows."""
import itertools
import json
import random


def cases():
    subjects = ["客户说", "对方盼着", "采购方希望", "买家提出", "甲方想让我们",
                "客户期望", "下游要求", "采购那边想要", "订货方想要", "买家希望"]
    dates = ["周五前", "这周", "月底", "明早", "本周内", "三天内", "节前", "本月内", "下周", "今天"]
    endings = ["交货，不是我方承诺", "交货，我没答应", "发货，不能当我方保证",
               "交货，别写成确认了", "发货，这只是需求", "发货，咱们没说行",
               "发货，不代表我们同意", "交货，没确认能做到", "送货，不能算答应了",
               "送达，只是单方期望"]
    data = ["".join(x) for x in itertools.product(subjects, dates, endings)]
    random.Random(43).shuffle(data)
    assert len(set(data)) == 1000
    return [data[i:i+10] for i in range(0, len(data), 10)]


if __name__ == "__main__":
    for i, window in enumerate(cases()):
        print(i+1, json.dumps(window, ensure_ascii=False))
