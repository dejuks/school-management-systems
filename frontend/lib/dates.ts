const ET_MONTHS = ["Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit", "Megabit", "Miyazya", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume"];
const ET_MONTHS_AM = ["መስከረም", "ጥቅምት", "ኅዳር", "ታኅሣሥ", "ጥር", "የካቲት", "መጋቢት", "ሚያዝያ", "ግንቦት", "ሰኔ", "ሐምሌ", "ነሐሴ", "ጳጉሜን"];
const EPOCH = Math.round(Date.UTC(2026, 8, 11) / 86400000) - (365 * 2018 + 504); // 1 Meskerem 2019

export function toEthiopian(iso: string): [number, number, number] {
  const days = Math.round(Date.parse(iso.slice(0, 10) + "T00:00:00Z") / 86400000) - EPOCH;
  const year = Math.floor((4 * days + 1463) / 1461);
  const rest = days - (365 * (year - 1) + Math.floor(year / 4));
  return [year, Math.floor(rest / 30) + 1, (rest % 30) + 1];
}

export function formatDate(iso: string | null | undefined, calendar = "both", language = "en") {
  if (!iso) return "";
  const gregorian = new Date(iso.slice(0, 10) + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const [y, m, d] = toEthiopian(iso);
  const ethiopian = language === "am" ? `${ET_MONTHS_AM[m - 1]} ${d} ቀን ${y}` : `${d} ${ET_MONTHS[m - 1]} ${y}`;
  return calendar === "gregorian" ? gregorian : calendar === "ethiopian" ? ethiopian : `${gregorian} (${ethiopian})`;
}

/** Today in the school's time zone, as YYYY-MM-DD. */
export const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Africa/Addis_Ababa" });
