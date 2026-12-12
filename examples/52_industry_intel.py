"""行业情报名单与时序：intel_list 当期全名单一次取全榜，intel_series 盯单指标走势。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/52_industry_intel.py
学到：intel_list 长表每行=（主体×指标）、unit 列逐行自描述、跨族禁加总；
  intel_series 的 n 是期档数不是行数（每期档内含当期全主体行）、返回行数=该主体
  有值的期数；主体名须与披露原文精确匹配（「比亚迪汽车」≠「比亚迪」）；
  同比列（*_yoy）源已是小数（-0.165 = -16.5%），勿再 ÷100
文档：docs/GUIDE.md（§6.2 宏观与行业时序）+ docs/API.md（宏观数据章·行业情报）
"""
from typing import Any

import wmshare
from wmshare import WmshareError


def main(cli: Any = None) -> None:
    if cli is None:
        cli = wmshare.Client.from_env()

    # ① 当期名单：乘联会厂商排行（cpcatop）——一次调用即当期全部在榜厂商×指标
    #    长表行形：family/period/name/metric/metric_value/unit（unit 逐行自描述）
    df = cli.macro.intel_list("cpcatop")
    print(f"\n== ① 乘联会当期厂商排行（intel_list，{len(df)} 行=在榜厂商×指标列）==")

    #    抽「批发量」列做当期榜：unit=万辆；同比列（wholesale_yoy）已是小数
    whole = df[df["metric"] == "wholesale"].sort_values("metric_value", ascending=False)
    print(f"\n-- 批发量当期榜（wholesale=万辆，期次 {whole['period'].iloc[0] if len(whole) else '-'}）--")
    print(whole[["name", "metric_value", "unit"]].to_string(index=False))

    yoy = df[df["metric"] == "wholesale_yoy"]
    if len(yoy):
        print("\n-- 同批发量同比（wholesale_yoy=小数，-0.165 即 -16.5%，勿再 ÷100）--")
        print(yoy[["name", "metric_value"]].to_string(index=False))

    # ② 名单面兼作枚举目录：给下拉框提供主体候选名（intel_series 的 name 取值来源）
    names = sorted(df["name"].unique())
    print(f"\n-- 当期在榜主体（intel_series 的 name 须与之一字不差）：{names}")

    # ③ 时序面：单主体单指标多期——盯「比亚迪汽车批发量」近 12 期
    #    n 是期档数不是行数：返回行数 = 该主体有值的期数（可能 < n）；period 升序
    ts = cli.macro.intel_series("cpcatop", "比亚迪汽车", "wholesale", 12)
    print(f"\n== ③ 比亚迪汽车批发量近 12 期（intel_series，实得 {len(ts)} 期）==")
    if len(ts):
        first, last = ts.iloc[0], ts.iloc[-1]
        print(f"旧→新：{first['period']}={first['metric_value']}{first['unit']}"
              f" → {last['period']}={last['metric_value']}{last['unit']}")
        print(ts[["period", "metric_value", "unit"]].to_string(index=False))

    # ④ 跨族对照（禁加总演示）：新势力月交付（nevm）量纲是「辆」，与 cpcatop 的
    #    「万辆」不能相加或直接比较——同表混排必须带 unit 列。
    nev = cli.macro.intel_list("nevm")
    print("\n== ④ 新势力月交付当期榜（nevm，unit=辆；与 ① 万辆跨族禁加总）==")
    if len(nev) == 0:
        # 空表是合法返回（该族当期无档/源侧未更新）——不伪造数据
        print("（当期无档：nevm 返回空表，稍后再试或换族）")
    else:
        sales = nev[nev["metric"] == "sales"].sort_values("metric_value", ascending=False)
        print(sales[["name", "metric_value", "unit"]].head(5).to_string(index=False))


if __name__ == "__main__":
    try:
        main()
    except WmshareError as e:
        # 消息自带修复步骤（限流/凭证/参数），原样打印
        print(e)
