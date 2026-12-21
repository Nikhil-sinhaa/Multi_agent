import os

from tavily import TavilyClient


def tavily_search(query):
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    response = client.search(
        query=query,
        max_results=5, timeout=10
    )
    results = []

    for i , r in enumerate(response["results"],1):
        title = r.get("title","Unknown Title")
        url = r.get("url","")
        snippet = r.get("content","").strip()
        if len(snippet)>300:
            snippet = snippet [:300].rsplit(" ",1)[0]+"…"
        results.append(f"""
       {i}. **{title}**\n{url}\n\n{snippet}\n
        """)
    return "\n\n".join(results) if results else "No results found"