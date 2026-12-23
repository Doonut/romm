import { describe, expect, it } from "vitest";

type Messages = Record<string, string>;

const LOCALES = "../locales";
const translations = import.meta.glob<Messages>(
  "../locales/*/share-link.json",
  {
    eager: true,
    import: "default",
  },
);
const languagesOfRomm = Object.keys(
  import.meta.glob("../locales/*/common.json"),
).map((path) => path.replace("/common.json", ""));
const sources = import.meta.glob<string>(["./*.{ts,vue}", "!./*.test.ts"], {
  eager: true,
  import: "default",
  query: "?raw",
});

const english = translations[`${LOCALES}/en_US/share-link.json`] ?? {};

function placeholders(message = ""): string[] {
  return (message.match(/\{[\w-]+\}/g) ?? []).toSorted();
}

it("has every string the feature shows, and no others", () => {
  const used = Object.values(sources).flatMap((source) =>
    [...source.matchAll(/["'`]share-link\.([\w-]+)/g)].map(([, key]) => key),
  );

  expect(Object.keys(english).toSorted()).toEqual(
    [...new Set(used)].toSorted(),
  );
});

describe.each(Object.entries(translations))("%s", (path, messages) => {
  it("has the same strings and placeholders as the English one", () => {
    expect(Object.keys(messages)).toEqual(Object.keys(english));
    for (const [key, message] of Object.entries(messages)) {
      expect(placeholders(message), key).toEqual(placeholders(english[key]));
    }
  });

  // On its own, our file would add an otherwise empty language to RomM's list.
  it("is for a language RomM has", () => {
    expect(languagesOfRomm).toContain(path.replace("/share-link.json", ""));
  });
});
