export const PAGES = ["Dashboard", "Find Leads", "Review Leads", "Pipeline", "Export", "Runs", "Memory", "Settings", "Health Report"];

export const MARKET_OPTIONS = {
  "United Arab Emirates": ["Dubai", "Abu Dhabi", "Sharjah", "Ras Al Khaimah", "Ajman", "Palm Jumeirah", "Downtown Dubai", "Dubai Marina", "Business Bay", "Jumeirah Village Circle", "Dubai Hills", "Jumeirah Beach Residence"],
  India: ["Mumbai", "Pune", "Delhi NCR", "Gurgaon", "Bangalore", "Hyderabad", "Chennai", "Ahmedabad", "Kolkata", "Noida", "Navi Mumbai", "Thane", "Kochi", "Jaipur", "Surat"],
  "United States": ["New York City", "Manhattan", "Brooklyn", "Los Angeles", "Beverly Hills", "San Francisco", "San Diego", "Orange County", "Miami", "Palm Beach", "Dallas", "Austin", "Houston", "Boston", "Scottsdale", "Las Vegas"],
  "United Kingdom": ["London", "Manchester", "Birmingham", "Edinburgh", "Bristol", "Oxford", "Cambridge", "Liverpool", "Leeds", "Glasgow", "Bath", "Surrey"],
  Canada: ["Toronto", "Vancouver", "Montreal", "Calgary", "Ottawa", "Edmonton", "Mississauga", "Victoria", "Kelowna", "Halifax"],
  Australia: ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Gold Coast", "Canberra", "Hobart", "Darwin", "Newcastle"],
  Singapore: ["Singapore", "Orchard", "Marina Bay", "Sentosa", "Tanjong Pagar", "Bukit Timah", "River Valley", "Newton"],
  Qatar: ["Doha", "The Pearl", "Lusail", "West Bay", "Al Wakrah", "Msheireb", "Al Sadd"],
  "Saudi Arabia": ["Riyadh", "Jeddah", "Dammam", "Khobar", "Mecca", "Medina", "NEOM", "Diriyah"],
  Bahrain: ["Manama", "Seef", "Amwaj Islands", "Juffair", "Riffa", "Diyar Al Muharraq"],
  Kuwait: ["Kuwait City", "Salmiya", "Hawalli", "Mahboula", "Fintas", "Jabriya"],
  Oman: ["Muscat", "Al Mouj", "Salalah", "Sohar", "Nizwa", "Seeb"],
  "South Africa": ["Cape Town", "Johannesburg", "Sandton", "Durban", "Pretoria", "Stellenbosch", "Umhlanga"],
  France: ["Paris", "Nice", "Cannes", "Lyon", "Bordeaux", "Marseille", "Monaco-adjacent"],
  Germany: ["Berlin", "Munich", "Frankfurt", "Hamburg", "Dusseldorf", "Stuttgart", "Cologne"],
  Spain: ["Madrid", "Barcelona", "Marbella", "Malaga", "Valencia", "Alicante", "Ibiza", "Mallorca"],
  Portugal: ["Lisbon", "Porto", "Algarve", "Cascais", "Estoril", "Braga", "Madeira"],
  Italy: ["Milan", "Rome", "Florence", "Venice", "Turin", "Lake Como", "Naples"],
  Switzerland: ["Zurich", "Geneva", "Basel", "Lausanne", "Lugano", "St Moritz"],
  Netherlands: ["Amsterdam", "Rotterdam", "The Hague", "Utrecht", "Eindhoven", "Haarlem"],
  Turkey: ["Istanbul", "Ankara", "Izmir", "Antalya", "Bodrum", "Bursa", "Alanya"],
  Greece: ["Athens", "Mykonos", "Santorini", "Thessaloniki", "Crete", "Rhodes"],
  Malaysia: ["Kuala Lumpur", "Johor Bahru", "Penang", "Petaling Jaya", "Mont Kiara", "Kota Kinabalu"],
  Thailand: ["Bangkok", "Phuket", "Pattaya", "Chiang Mai", "Koh Samui", "Hua Hin"],
  Indonesia: ["Jakarta", "Bali", "Surabaya", "Bandung", "Tangerang", "Medan"],
  Philippines: ["Manila", "Makati", "Bonifacio Global City", "Cebu", "Davao", "Quezon City"],
  Japan: ["Tokyo", "Osaka", "Kyoto", "Yokohama", "Fukuoka", "Nagoya"],
  "South Korea": ["Seoul", "Busan", "Incheon", "Gangnam", "Jeju", "Daegu"],
  "Hong Kong": ["Hong Kong", "Central", "Kowloon", "Mid-Levels", "Repulse Bay", "Discovery Bay"],
  Mexico: ["Mexico City", "Cancun", "Tulum", "Playa del Carmen", "Monterrey", "Guadalajara", "Los Cabos"],
  Brazil: ["Sao Paulo", "Rio de Janeiro", "Brasilia", "Florianopolis", "Balneario Camboriu", "Curitiba"],
  Argentina: ["Buenos Aires", "Palermo", "Recoleta", "Cordoba", "Mendoza", "Rosario"],
  Chile: ["Santiago", "Las Condes", "Vitacura", "Valparaiso", "Vina del Mar", "Concepcion"],
  Egypt: ["Cairo", "New Cairo", "Sheikh Zayed City", "Alexandria", "North Coast", "New Capital"],
  Morocco: ["Casablanca", "Marrakech", "Rabat", "Tangier", "Agadir", "Fes"],
};

export function cityOptionsFor(country) {
  return ["Any city", ...(MARKET_OPTIONS[country] || ["Capital city", "Business district", "Luxury district"])];
}

export function defaultCityFor(country) {
  return cityOptionsFor(country)[1] || "Any city";
}

export const EXPORT_SCOPES = {
  current_run_only: "Export this run only",
  never_exported_only: "Export records never exported before",
  updated_since_last_export: "Export records updated since last export",
  selected_leads_only: "Export selected records only",
  all_approved_reexport: "Re-export all approved records",
};

export const SAFE_COLUMNS = [
  "Priority",
  "Company",
  "Website",
  "Location",
  "Business Type",
  "Business Entity Type",
  "Target Match",
  "Contact Method",
  "Contact Details",
  "Email Status",
  "Decision Maker Name",
  "Decision Maker Title",
  "Contact Status",
  "Why This Is A Good Lead",
  "What To Check Before Contacting",
  "Best Next Action",
  "Lead Usefulness",
  "Last Checked",
];

export const PIPELINE_STATUSES = [
  ["not_contacted", "Not Contacted"],
  ["contacted", "Contacted"],
  ["replied_interested", "Replied Interested"],
  ["replied_not_interested", "Replied Not Interested"],
  ["meeting_booked", "Meeting Booked"],
  ["meeting_done", "Meeting Done"],
  ["closed_won", "Closed Won"],
  ["closed_lost", "Closed Lost"],
  ["dead", "Dead"],
];
