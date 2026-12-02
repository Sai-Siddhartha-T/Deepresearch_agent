import { readFile } from "node:fs/promises";
import path from "node:path";
import { ResearchApp } from "@/components/ResearchApp";
import type { NotebookReport, ResearchSource } from "@/types/research";

const examples = [
  ["batteries", "Solid-state battery commercialization"],
  ["nvda", "NVIDIA market outlook"],
  ["amd", "AMD competitive landscape"],
];

export default async function Home() {
  const samples = await Promise.all(
    examples.map(async ([slug, title]): Promise<NotebookReport> => {
      const base = path.join(process.cwd(), "..", "reports", slug + "-live");
      const [json, markdown] = await Promise.all([
        readFile(base + ".json", "utf8"),
        readFile(base + ".md", "utf8"),
      ]);
      const data = JSON.parse(json.replace(/^\uFEFF/, ""));
      return {
        id: slug,
        title,
        query: data.query,
        created: data.generated_at,
        markdown,
        sample: true,
        stats: data.stats,
        sources: data.sources.map(
          ({ id, title, url, domain, tier, fetched }: ResearchSource) => ({
            id,
            title,
            url,
            domain,
            tier,
            fetched,
          }),
        ),
      };
    }),
  );
  return <ResearchApp samples={samples} />;
}
