"""公告 PDF 全文：关键词检索 → 读正文/读经营评述 → 状态 → 按 URL/file_key 定位。

前提：凭证可选——无凭证自动免注册免费试用；pdf_doc 覆盖公告 PDF 的提取文本
运行：python examples/62_pdf_doc_flow.py
学到：先 search(title=…) 用关键词定位，再拿返回行的 file_key/source_url；
      search 只回元数据（不含正文）；read_text 前 4000 字预览（text_truncated）；
      read_markdown 给经营评述 mda；status 看转换进度；find_by_url/find_by_key
      用同一 file_key 定位文档行；has_markdown 与 status=fetched 才是就绪
文档：docs/API.md「公告与研报」章、docs/GUIDE.md（核心概念）
"""
from __future__ import annotations

import wmshare


def main(cli: wmshare.Client | None = None) -> None:
    cli = cli or wmshare.Client.from_env()

    rows = cli.pdf_doc.search(title="超募资金", limit=10)
    print(f"① pdf_doc.search(title='超募资金') → {len(rows)} 行")
    if not len(rows):
        print("   该关键词没有命中；换个 title/stock_code 再试（不是报错）。")
        return
    r = rows.iloc[0]
    file_key = r.get("file_key")
    source_url = r.get("source_url")
    print(f"   {r.get('announce_date')} {r.get('title')}")
    print(f"   has_markdown={r.get('has_markdown')} status={r.get('status')}"
          f" text_chars={r.get('text_chars')}")

    text = cli.pdf_doc.read_text(file_key=file_key)
    print(f"\n② read_text → ok={text.get('ok')} status={text.get('status')}"
          f" 文本 {len(text.get('text') or '')} 字 truncated={text.get('text_truncated')}")

    mda = cli.pdf_doc.read_markdown(file_key=file_key)
    print(f"\n③ read_markdown → ok={mda.get('ok')} 经营评述 {len(mda.get('mda') or '')} 字"
          f" note={str(mda.get('note'))[:40]}…")

    st = cli.pdf_doc.status(file_key=file_key)
    print(f"\n④ status → {st.get('status')} has_markdown={st.get('has_markdown')}"
          f" convert_policy={st.get('convert_policy')}")

    by_url = cli.pdf_doc.find_by_url(url=source_url)
    print(f"\n⑤ find_by_url → {by_url.get('title') if by_url else 'None'}")

    by_key = cli.pdf_doc.find_by_key(file_key=file_key)
    print(f"\n⑥ find_by_key → file_key={by_key.get('file_key') if by_key else 'None'}"
          f" status={by_key.get('status') if by_key else ''}")


if __name__ == "__main__":
    try:
        main()
    except wmshare.WmshareError as e:
        print(f"[wmshare] {e.message}")
        raise SystemExit(1) from None
