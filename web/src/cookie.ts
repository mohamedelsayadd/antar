const YEAR = 60 * 60 * 24 * 365;

/** Choices are kept in cookies, because localStorage is lost when Antar starts on another port. */
export function saveChoice(name: string, value: string): void {
  document.cookie = `antar_${name}=${value}; path=/; max-age=${YEAR}; SameSite=Strict`;
}

export function savedChoice<T extends string>(name: string, allowed: readonly T[]): T | undefined {
  const value = new RegExp(`(?:^|; )antar_${name}=(\\w+)`).exec(document.cookie)?.[1];
  return allowed.find((choice) => choice === value);
}
