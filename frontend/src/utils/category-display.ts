import config from "../../../data/catalog/category_display.json";

export function categoryDisplay(name: string): string {
  return Object.entries(config.names).find(([key]) => key.toLowerCase() === name.trim().toLowerCase())?.[1] ?? name;
}
