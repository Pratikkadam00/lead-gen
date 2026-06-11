from __future__ import annotations

from typing import Dict, List


COUNTRY_CITY_PRESETS: Dict[str, Dict[str, List[str]]] = {
    "United Arab Emirates": {
        "Dubai": ["Downtown Dubai", "Dubai Marina", "Business Bay", "Palm Jumeirah", "Jumeirah", "Dubai Hills"],
        "Abu Dhabi": ["Saadiyat Island", "Yas Island", "Al Reem Island", "Al Raha Beach", "Corniche"],
        "Sharjah": ["Aljada", "Al Khan", "Muwaileh", "Al Majaz", "Tilal City"],
        "Ras Al Khaimah": ["Al Marjan Island", "Mina Al Arab", "Al Hamra", "Downtown RAK"],
        "Ajman": ["Ajman Corniche", "Al Zorah", "Emirates City", "Al Nuaimiya"],
    },
    "India": {
        "Mumbai": ["Worli", "Bandra", "Juhu", "Lower Parel", "Powai", "BKC"],
        "Delhi": ["South Delhi", "Vasant Vihar", "Defence Colony", "Golf Links", "Dwarka"],
        "Gurugram": ["Golf Course Road", "DLF Phase 5", "Cyber City", "Sohna Road", "MG Road"],
        "Bengaluru": ["Whitefield", "Indiranagar", "Koramangala", "Hebbal", "Sarjapur Road"],
        "Hyderabad": ["Jubilee Hills", "Banjara Hills", "HITEC City", "Gachibowli", "Kokapet"],
        "Pune": ["Koregaon Park", "Kalyani Nagar", "Baner", "Wakad", "Hinjewadi"],
        "Chennai": ["Nungambakkam", "Adyar", "OMR", "ECR", "Anna Nagar"],
        "Goa": ["Assagao", "Siolim", "Anjuna", "Candolim", "Panaji"],
    },
    "United States": {
        "New York": ["Manhattan", "Tribeca", "Upper East Side", "SoHo", "Brooklyn Heights"],
        "Los Angeles": ["Beverly Hills", "Bel Air", "Malibu", "Hollywood Hills", "Santa Monica"],
        "Miami": ["Brickell", "Miami Beach", "Coconut Grove", "Coral Gables", "Sunny Isles"],
        "Dallas": ["Highland Park", "University Park", "Uptown", "Preston Hollow", "Frisco"],
        "Austin": ["West Lake Hills", "Downtown Austin", "Tarrytown", "Barton Creek", "Lake Travis"],
        "Houston": ["River Oaks", "Memorial", "The Heights", "Tanglewood", "West University"],
        "San Francisco": ["Pacific Heights", "Noe Valley", "Marina District", "Nob Hill", "SOMA"],
        "Chicago": ["Lincoln Park", "Gold Coast", "River North", "West Loop", "Lakeview"],
    },
    "United Kingdom": {
        "London": ["Mayfair", "Knightsbridge", "Chelsea", "Belgravia", "Kensington"],
        "Manchester": ["Deansgate", "Spinningfields", "Ancoats", "Salford Quays", "Didsbury"],
        "Birmingham": ["Edgbaston", "Jewellery Quarter", "Harborne", "Moseley", "Solihull"],
        "Edinburgh": ["New Town", "Stockbridge", "Morningside", "West End", "Leith"],
        "Bristol": ["Clifton", "Redland", "Harbourside", "Southville", "Cotham"],
    },
    "Canada": {
        "Toronto": ["Yorkville", "Rosedale", "Forest Hill", "King West", "The Annex"],
        "Vancouver": ["Coal Harbour", "Kitsilano", "Yaletown", "West End", "Point Grey"],
        "Montreal": ["Westmount", "Old Montreal", "Outremont", "Griffintown", "Ville-Marie"],
        "Calgary": ["Mount Royal", "Beltline", "Kensington", "Aspen Woods", "Elbow Park"],
        "Ottawa": ["The Glebe", "Westboro", "Rockcliffe Park", "Centretown", "Old Ottawa South"],
    },
    "Australia": {
        "Sydney": ["Double Bay", "Bondi", "Mosman", "Barangaroo", "Surry Hills"],
        "Melbourne": ["Toorak", "South Yarra", "Brighton", "Docklands", "Carlton"],
        "Brisbane": ["New Farm", "Teneriffe", "Hamilton", "South Bank", "Ascot"],
        "Perth": ["Cottesloe", "Subiaco", "South Perth", "Claremont", "Applecross"],
        "Gold Coast": ["Surfers Paradise", "Broadbeach", "Main Beach", "Burleigh Heads", "Palm Beach"],
    },
    "Singapore": {
        "Singapore": ["Orchard", "Marina Bay", "Sentosa", "River Valley", "Bukit Timah", "Tanjong Pagar"],
    },
    "Saudi Arabia": {
        "Riyadh": ["King Abdullah Financial District", "Al Olaya", "Diriyah", "Hittin", "Al Malqa"],
        "Jeddah": ["Corniche", "Obhur", "Al Hamra", "Al Rawdah", "Jeddah Waterfront"],
        "Dammam": ["Al Shati", "Al Faisaliyah", "Corniche", "Al Khalidiyah", "Dhahran"],
        "Khobar": ["Corniche", "Al Aqrabiyah", "Al Ulaya", "Aziziyah", "Golden Belt"],
        "NEOM": ["Oxagon", "The Line", "Trojena", "Sindalah", "Magna"],
    },
    "Qatar": {
        "Doha": ["The Pearl", "West Bay", "Lusail", "Msheireb", "Al Waab"],
        "Lusail": ["Marina District", "Fox Hills", "Waterfront", "Entertainment City", "Energy City"],
        "Al Wakrah": ["Ezdan Oasis", "Al Wukair", "Seafront", "Mesaieed", "Al Janoub"],
        "Al Rayyan": ["Education City", "Al Gharrafa", "Muaither", "Al Waab", "Aspire Zone"],
        "Umm Salal": ["Umm Salal Mohammed", "Barzan", "Al Kharaitiyat", "Izghawa", "Rawdat Al Hamama"],
    },
    "Thailand": {
        "Bangkok": ["Sukhumvit", "Thonglor", "Silom", "Sathorn", "Riverside"],
        "Phuket": ["Laguna", "Kamala", "Surin", "Bang Tao", "Rawai"],
        "Pattaya": ["Jomtien", "Pratumnak", "Wongamat", "Na Jomtien", "Central Pattaya"],
        "Chiang Mai": ["Nimmanhaemin", "Old City", "Hang Dong", "Mae Rim", "Riverside"],
        "Hua Hin": ["Khao Takiab", "Black Mountain", "Central Hua Hin", "Cha-Am", "Hin Lek Fai"],
    },
    "Malaysia": {
        "Kuala Lumpur": ["KLCC", "Mont Kiara", "Bangsar", "Damansara Heights", "Bukit Bintang"],
        "Penang": ["George Town", "Gurney", "Batu Ferringhi", "Tanjung Bungah", "Bayan Lepas"],
        "Johor Bahru": ["Iskandar Puteri", "Danga Bay", "Mount Austin", "Bukit Indah", "Medini"],
        "Kota Kinabalu": ["Likas", "Sutera Harbour", "Tanjung Aru", "CBD", "Penampang"],
        "Melaka": ["Jonker", "Klebang", "Ayer Keroh", "Banda Hilir", "Ujong Pasir"],
    },
    "Indonesia": {
        "Jakarta": ["SCBD", "Menteng", "Kemang", "Pondok Indah", "Kuningan"],
        "Bali": ["Canggu", "Seminyak", "Ubud", "Uluwatu", "Sanur"],
        "Surabaya": ["West Surabaya", "Citraland", "Darmo", "Pakuwon", "Graha Family"],
        "Bandung": ["Dago", "Setiabudi", "Ciumbuleuit", "Pasteur", "Braga"],
        "Medan": ["Polonia", "Kesawan", "Sudirman", "Setiabudi", "CBD Polonia"],
    },
    "Germany": {
        "Berlin": ["Mitte", "Charlottenburg", "Prenzlauer Berg", "Kreuzberg", "Potsdamer Platz"],
        "Munich": ["Altstadt", "Schwabing", "Bogenhausen", "Maxvorstadt", "Lehel"],
        "Frankfurt": ["Westend", "Innenstadt", "Sachsenhausen", "Nordend", "Europaviertel"],
        "Hamburg": ["HafenCity", "Eppendorf", "Blankenese", "Winterhude", "Alster"],
        "Dusseldorf": ["Oberkassel", "Carlstadt", "Pempelfort", "MedienHafen", "Kaiserswerth"],
    },
    "France": {
        "Paris": ["16th arrondissement", "7th arrondissement", "Le Marais", "Saint-Germain", "Neuilly-sur-Seine"],
        "Nice": ["Promenade des Anglais", "Cimiez", "Mont Boron", "Old Nice", "Carré d'Or"],
        "Cannes": ["Croisette", "Californie", "Palm Beach", "Le Suquet", "Banane"],
        "Lyon": ["Presqu'île", "Croix-Rousse", "Confluence", "Fourvière", "Part-Dieu"],
        "Bordeaux": ["Chartrons", "Caudéran", "Triangle d'Or", "Bastide", "Saint-Seurin"],
    },
    "Spain": {
        "Madrid": ["Salamanca", "Chamberí", "Retiro", "Chamartín", "La Moraleja"],
        "Barcelona": ["Eixample", "Sarria", "Pedralbes", "Diagonal Mar", "Gothic Quarter"],
        "Marbella": ["Golden Mile", "Puerto Banus", "Sierra Blanca", "Nueva Andalucia", "La Zagaleta"],
        "Valencia": ["Ciutat Vella", "Ruzafa", "El Pla del Remei", "Patacona", "Campanar"],
        "Malaga": ["Limonar", "Pedregalejo", "Centro", "Teatinos", "East Malaga"],
    },
    "Portugal": {
        "Lisbon": ["Chiado", "Avenida da Liberdade", "Príncipe Real", "Alfama", "Parque das Nações"],
        "Porto": ["Foz", "Boavista", "Ribeira", "Cedofeita", "Matosinhos"],
        "Algarve": ["Vilamoura", "Quinta do Lago", "Vale do Lobo", "Lagos", "Albufeira"],
        "Cascais": ["Estoril", "Guia", "Quinta da Marinha", "Centro", "Parede"],
        "Braga": ["Centro", "Nogueira", "Gualtar", "Fraião", "Real"],
    },
    "Italy": {
        "Milan": ["Brera", "Porta Nuova", "CityLife", "Quadrilatero", "Navigli"],
        "Rome": ["Prati", "Parioli", "Centro Storico", "Trastevere", "Aventino"],
        "Florence": ["Centro Storico", "Oltrarno", "Campo di Marte", "Poggio Imperiale", "San Niccolò"],
        "Venice": ["San Marco", "Dorsoduro", "Cannaregio", "Giudecca", "Lido"],
        "Naples": ["Chiaia", "Vomero", "Posillipo", "Centro Storico", "Mergellina"],
    },
    "Japan": {
        "Tokyo": ["Minato", "Shibuya", "Roppongi", "Aoyama", "Ginza"],
        "Osaka": ["Umeda", "Namba", "Tennoji", "Kitahama", "Honmachi"],
        "Kyoto": ["Gion", "Nakagyo", "Higashiyama", "Shimogyo", "Arashiyama"],
        "Yokohama": ["Minato Mirai", "Naka", "Yamate", "Kannai", "Aoba"],
        "Fukuoka": ["Tenjin", "Hakata", "Momochi", "Daimyo", "Ohori"],
    },
    "Turkey": {
        "Istanbul": ["Bebek", "Nisantasi", "Levent", "Etiler", "Bosphorus"],
        "Ankara": ["Cankaya", "Oran", "Gaziosmanpasa", "Kavaklidere", "Incek"],
        "Izmir": ["Alsancak", "Cesme", "Karsiyaka", "Bornova", "Urla"],
        "Antalya": ["Lara", "Konyaalti", "Kalkan", "Belek", "Kas"],
        "Bodrum": ["Yalikavak", "Turkbuku", "Gumusluk", "Gundogan", "Bitez"],
    },
}


NICHE_PRESETS = [
    "luxury real estate developers",
    "premium real estate brokerages",
    "new project developers",
    "off-plan property developers",
    "luxury property consultants",
    "new construction sales teams",
    "estate agents luxury homes",
    "branded residences developers",
    "villa and penthouse specialists",
    "project marketing companies",
]


TARGET_TYPE_PRESETS = [
    "developer / premium brokerage",
    "luxury developer",
    "premium brokerage",
    "new launch project company",
    "property consultant",
    "real estate agency",
    "estate agency",
    "realtor team",
    "new construction sales team",
    "project marketing company",
]


def country_options() -> List[str]:
    return list(COUNTRY_CITY_PRESETS.keys())


def city_options(country: str) -> List[str]:
    return list(COUNTRY_CITY_PRESETS.get(country, {}).keys())


def area_options(country: str, city: str) -> List[str]:
    return COUNTRY_CITY_PRESETS.get(country, {}).get(city, [])
