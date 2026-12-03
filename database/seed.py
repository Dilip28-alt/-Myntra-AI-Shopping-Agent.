"""
Deterministic, idempotent database seed script for Day 1.

Populates PostgreSQL with realistic Myntra-style shopping data:
- 108 products across all 6 categories (18 per category)
- 450+ size variants in `product_variants` with varied stock levels (including 0 and 1)
- 25 Indian customers across major cities
- 48 orders across all lifecycle statuses (with realistic delivery dates)
- Realistic order_items matching official product prices
- 6 return records on delivered/returned orders
- 3 active sample carts with cart_items

Usage:
    python database/seed.py          # Seeds database if empty (idempotent)
    python database/seed.py --force  # Resets tables and re-seeds fresh data
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

# Allow running directly from the project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import create_session
from backend.app.models import (
    Cart,
    CartItem,
    Customer,
    Order,
    OrderItem,
    Product,
    ProductVariant,
    ReturnRequest,
)
from database.init_db import init_database

# Fixed random seed so every developer gets reproducible catalog & test data
RNG = random.Random(42)

# Clean placeholder product imagery grouped by category (for Day 3 UI cards)
CATEGORY_IMAGE_URLS: dict[str, str] = {
    "Shirts": "https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=600&q=80",
    "T-Shirts": "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?auto=format&fit=crop&w=600&q=80",
    "Jeans": "https://images.unsplash.com/photo-1542272604-787c3835535d?auto=format&fit=crop&w=600&q=80",
    "Shoes": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=600&q=80",
    "Dresses": "https://images.unsplash.com/photo-1595777457583-95e059d581b8?auto=format&fit=crop&w=600&q=80",
    "Accessories": "https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=600&q=80",
}

CATEGORY_SIZES: dict[str, list[str]] = {
    "Shirts": ["38", "40", "42", "44"],
    "T-Shirts": ["S", "M", "L", "XL", "XXL"],
    "Jeans": ["28", "30", "32", "34", "36"],
    "Shoes": ["UK 7", "UK 8", "UK 9", "UK 10", "UK 11"],
    "Dresses": ["XS", "S", "M", "L", "XL"],
    "Accessories": ["One Size"],
}


def build_product_catalog() -> list[dict]:
    """
    Build 108 realistic Myntra-style products (18 in each of the 6 categories).

    Includes several Black formal shirts under ₹1500 so the flagship prompt
    ("I need a black formal shirt, size 40, under 1500 rupees") returns rich,
    accurate results right out of the box.
    """
    catalog: list[dict] = []

    # --- 1. SHIRTS (18 products) ---
    shirts = [
        # Flagship demo items: Black formal shirts under ₹1500
        ("Solid Black Slim Fit Formal Shirt", "Louis Philippe", "Black", 1399, "Crisp pure-cotton formal shirt with spread collar and mitered cuffs."),
        ("Jet Black Regular Fit Formal Shirt", "Van Heusen", "Black", 1299, "Wrinkle-resistant black formal shirt ideal for office and evening events."),
        ("Classic Black Tailored Formal Shirt", "Peter England", "Black", 1099, "Breathable cotton-blend black formal shirt with curved hem."),
        ("Onyx Black Easy-Iron Formal Shirt", "Arrow", "Black", 1499, "Sharp formal silhouette in deep black with easy-iron finish."),
        ("Midnight Black Executive Formal Shirt", "Allen Solly", "Black", 1449, "Modern slim-fit black formal shirt with subtle sheen."),
        # Higher-priced black shirt (tests budget filtering > ₹1500)
        ("Luxury Satin Black Formal Shirt", "Raymond", "Black", 2199, "Premium 2-ply Giza cotton satin formal shirt in jet black."),
        # Other colours & styles
        ("Crisp White Slim Fit Formal Shirt", "Louis Philippe", "White", 1499, "Essential white formal shirt crafted from 100% combed cotton."),
        ("Sky Blue Twill Formal Shirt", "Van Heusen", "Blue", 1349, "Fine-twill sky blue shirt designed for all-day office comfort."),
        ("Navy Blue Oxford Casual Shirt", "Roadster", "Navy", 899, "Button-down Oxford cotton casual shirt in classic navy."),
        ("Olive Green Linen Casual Shirt", "H&M", "Green", 1599, "Relaxed breathable linen-cotton blend shirt for weekend wear."),
        ("Maroon Checked Cotton Casual Shirt", "Wrogn", "Maroon", 1199, "Bold tartan-check slim casual shirt with roll-up sleeve tabs."),
        ("Charcoal Grey Textured Formal Shirt", "Arrow", "Grey", 1649, "Subtle micro-dobby grey formal shirt with structured collar."),
        ("Powder Pink Slim Formal Shirt", "Allen Solly", "Pink", 1399, "Soft pastel pink cotton formal shirt for modern workwear."),
        ("Beige Mandarin Collar Linen Shirt", "Fabindia", "Beige", 1799, "Handloom-inspired mandarin collar linen shirt in warm beige."),
        ("Indigo Chambray Denim Shirt", "Levi's", "Blue", 1999, "Washed indigo chambray casual shirt with dual chest pockets."),
        ("Black & White Striped Casual Shirt", "Jack & Jones", "Black", 1249, "Vertical-stripe resort collar casual shirt in monochrome."),
        ("Burgundy Slim Fit Party Shirt", "Zara", "Red", 2299, "Sleek evening shirt with concealed placket and tailored fit."),
        ("Mustard Yellow Cotton Flannel Shirt", "Highlander", "Yellow", 799, "Soft brushed cotton casual shirt for layered street style."),
    ]
    for name, brand, colour, price, desc in shirts:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "Shirts",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    # --- 2. T-SHIRTS (18 products) ---
    tshirts = [
        ("Solid Black Crew Neck Cotton T-Shirt", "Roadster", "Black", 499, "Everyday heavyweight 100% cotton crewneck tee in matte black."),
        ("Rapid-Dry Black Training T-Shirt", "HRX", "Black", 699, "Sweat-wicking athletic performance tee with anti-microbial finish."),
        ("Essential White Pique Polo T-Shirt", "U.S. Polo Assn.", "White", 1199, "Breathable honeycomb pique polo with embroidered chest crest."),
        ("Navy Blue Graphic Streetwear T-Shirt", "Wrogn", "Navy", 649, "Relaxed-fit jersey tee with minimalist typographic back print."),
        ("Olive Oversized Drop-Shoulder T-Shirt", "H&M", "Green", 799, "Trendy boxy oversized fit in soft 220 GSM cotton jersey."),
        ("Dri-FIT Charcoal Running T-Shirt", "Nike", "Grey", 1495, "Lightweight performance running tee engineered for ventilation."),
        ("Crimson Red Active Polo T-Shirt", "Puma", "Red", 1299, "Sporty dryCELL polo shirt with ribbed collar and cuffs."),
        ("Royal Blue Classic Logo T-Shirt", "Adidas", "Blue", 1199, "Soft single-jersey cotton tee featuring iconic chest branding."),
        ("Pastel Lavender Relaxed T-Shirt", "Zara", "Purple", 999, "Minimalist washed-effect cotton tee in muted lavender."),
        ("Mustard Henley Neck Cotton T-Shirt", "Roadster", "Yellow", 599, "Three-button placket henley tee with soft slub texture."),
        ("Jet Black Slim Fit Polo T-Shirt", "Allen Solly", "Black", 1099, "Smart-casual solid black cotton polo with tipped collar."),
        ("Heather Grey Melange V-Neck T-Shirt", "Jack & Jones", "Grey", 549, "Soft everyday V-neck tee in breathable cotton-modal blend."),
        ("Teal Blue Striped Nautica T-Shirt", "Nautica", "Blue", 1399, "Yarn-dyed horizontal stripe tee with chest pocket detail."),
        ("Beige Minimalist Pocket T-Shirt", "Marks & Spencer", "Beige", 899, "Pure Supima cotton crewneck tee with stitched chest pocket."),
        ("Forest Green Seamless Gym T-Shirt", "HRX", "Green", 749, "Chafe-free seamless workout tee built for high-intensity training."),
        ("White & Black Raglan Baseball T-Shirt", "Bewakoof", "White", 449, "Contrast raglan sleeve casual tee in soft combed cotton."),
        ("Coral Pink Relaxed Resort T-Shirt", "Mango", "Pink", 949, "Light summer cotton tee in vibrant coral with rolled hems."),
        ("Maroon Bio-Washed Crew T-Shirt", "Highlander", "Maroon", 399, "Budget-friendly bio-washed cotton tee with smooth drape."),
    ]
    for name, brand, colour, price, desc in tshirts:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "T-Shirts",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    # --- 3. JEANS (18 products) ---
    jeans = [
        ("511 Slim Fit Dark Indigo Jeans", "Levi's", "Blue", 2499, "Iconic 511 slim-fit stretch denim in deep dark-indigo wash."),
        ("Jet Black Skinny Stretch Jeans", "Roadster", "Black", 1199, "Fade-resistant stay-black stretch jeans with five-pocket styling."),
        ("Mid-Wash Tapered Fit Denim Jeans", "Pepe Jeans", "Blue", 1899, "Comfortable mid-rise tapered denim with subtle whisker fading."),
        ("Charcoal Grey Slim Fit Jeans", "Jack & Jones", "Grey", 1799, "Versatile washed charcoal denim with added elastane for mobility."),
        ("Light Blue Relaxed Straight Jeans", "H&M", "Blue", 1999, "90s-inspired straight-leg rigid cotton denim in vintage sky wash."),
        ("Black Ripped Knee Tapered Jeans", "Wrogn", "Black", 1499, "Edgy distressed knee detailing on comfortable cotton-lycra denim."),
        ("512 Slim Tapered Clean Black Jeans", "Levi's", "Black", 2699, "Tailored narrow-leg black denim designed to pair with sneakers or boots."),
        ("Navy Clean-Look Stretch Jeans", "Flying Machine", "Navy", 1399, "Clean dark navy denim suitable for smart-casual Fridays."),
        ("Ice Blue Baggy Carpenter Jeans", "Zara", "Blue", 2799, "Wide-leg street denim with utility side loops and reinforced seams."),
        ("Washed Olive Cargo Denim Jeans", "Roadster", "Green", 1549, "Rugged twill-denim hybrid with gusseted side cargo pockets."),
        ("Classic White Straight Fit Jeans", "Mango", "White", 2199, "Crisp optic-white high-rise straight jeans in structured denim."),
        ("Dark Indigo Bootcut Retro Jeans", "Wrangler", "Blue", 1949, "Authentic western-cut bootcut denim with heritage stitching."),
        ("Ash Grey Comfort Stretch Jeans", "Spykar", "Grey", 1699, "Ultra-flexible knit-look denim offering jogger-like comfort."),
        ("Midnight Black Regular Fit Jeans", "Lee", "Black", 1849, "Timeless straight regular-fit black jeans built for daily durability."),
        ("Stonewashed Blue Distressed Jeans", "Mufti", "Blue", 2099, "Hand-sanded stonewash denim with mild thigh distressing."),
        ("Beige Twill Slim Fit Jeans", "U.S. Polo Assn.", "Beige", 1749, "Five-pocket beige cotton-twill jeans with subtle stretch."),
        ("Deep Blue High-Rise Mom Jeans", "Only", "Blue", 1899, "Flattering high-waist vintage-fit mom jeans with ankle crop."),
        ("Jet Black High-Waist Jeggings Jeans", "Vero Moda", "Black", 1449, "Super-stretch sculpted black denim with smooth waistband."),
    ]
    for name, brand, colour, price, desc in jeans:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "Jeans",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    # --- 4. SHOES (18 products) ---
    shoes = [
        ("Revolution 7 Black Running Shoes", "Nike", "Black", 3695, "Cushioned everyday road-running shoes with breathable mesh upper."),
        ("Smashic White Court Sneakers", "Puma", "White", 2499, "Clean tennis-inspired white sneakers with SoftFoam+ sockliner."),
        ("Ultrarun Grey Cushion Running Shoes", "Adidas", "Grey", 3299, "Responsive Bounce midsole sneakers built for daily 5K runs."),
        ("Classic Black Leather Oxford Formal Shoes", "Louis Philippe", "Black", 2999, "Polished full-grain leather cap-toe Oxfords for formal occasions."),
        ("Tan Brown Derby Leather Formal Shoes", "Red Tape", "Brown", 1899, "Hand-finished tan leather Derbies with cushioned TPR outsole."),
        ("Navy Mesh Slip-On Walking Shoes", "Skechers", "Navy", 3499, "Lightweight slip-on walking shoes with memory-foam insole."),
        ("All-Black Chunky Street Sneakers", "HRX", "Black", 1499, "Bold sculpted sole sneakers with padded ankle collar."),
        ("Olive Suede Casual Chelsea Boots", "Woodland", "Green", 3899, "Rugged water-resistant suede Chelsea boots with high-grip lug sole."),
        ("White & Blue Retro Basketball Sneakers", "Nike", "White", 4995, "Heritage low-top court silhouette with perforated toe box."),
        ("Crimson Red Nitro Training Shoes", "Puma", "Red", 3999, "Stable cross-training shoes engineered for gym agility drills."),
        ("Beige Minimalist Canvas Sneakers", "Roadster", "Beige", 999, "Lightweight everyday low-top canvas sneakers with vulcanized sole."),
        ("Dark Brown Penny Loafers", "Clarks", "Brown", 4299, "Supple leather slip-on loafers with flexible rubber sole."),
        ("Jet Black Knit Running Shoes", "Campus", "Black", 1299, "Budget-friendly breathable knit runners with air-capsule heel."),
        ("Silver & White Mesh Dad Sneakers", "New Balance", "Grey", 5499, "Retro-runner aesthetic with dual-density EVA cushioning."),
        ("Black Patent Block-Heel Pumps", "Metro", "Black", 1999, "Closed-toe formal block heels offering all-day office comfort."),
        ("Nude Beige Pointed-Toe Ballerinas", "Catwalk", "Beige", 1399, "Versatile cushioned flat ballerinas for work and ethnic wear."),
        ("Navy & White Classic Low Sneakers", "Adidas", "Blue", 2799, "Timeless three-stripe court sneakers with durable rubber cupsole."),
        ("Tan Leather Lace-Up Desert Boots", "Hush Puppies", "Brown", 3599, "Soft brushed suede ankle boots with shock-absorbing footbed."),
    ]
    for name, brand, colour, price, desc in shoes:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "Shoes",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    # --- 5. DRESSES (18 products) ---
    dresses = [
        ("Little Black Bodycon Midi Dress", "Zara", "Black", 2499, "Sleek knee-length black sheath dress with square neckline."),
        ("Floral Printed A-Line Summer Dress", "H&M", "Yellow", 1499, "Breezy viscose A-line midi dress with sunlit botanical prints."),
        ("Emerald Green Satin Wrap Dress", "Mango", "Green", 2899, "Lustrous drape satin wrap dress with tie-waist belt."),
        ("Crimson Red Fit & Flare Party Dress", "Vero Moda", "Red", 2199, "Structured cocktail fit-and-flare dress with pleated skirt."),
        ("Navy Blue Polka Dot Shirt Dress", "Marks & Spencer", "Navy", 2399, "Belted button-through midi shirt dress ideal for workwear."),
        ("Blush Pink Chiffon Maxi Dress", "Forever New", "Pink", 3999, "Romantic tiered chiffon maxi dress with flutter sleeves."),
        ("Black Ribbed Knit Sweater Dress", "Only", "Black", 1799, "Stretch ribbed knit midi dress for effortless autumn layering."),
        ("Ivory White Eyelet Lace Sundress", "Zara", "White", 2699, "Broderie anglaise cotton sundress with scalloped hem."),
        ("Mustard Ethnic Block-Print Maxi Dress", "Biba", "Yellow", 1999, "Festive cotton flared maxi dress with traditional gold foil print."),
        ("Royal Blue Pleated Georgette Dress", "FabAlley", "Blue", 1699, "Flowy accordion-pleated sleeveless dress in rich cobalt blue."),
        ("Maroon Velvet Evening Shift Dress", "H&M", "Maroon", 2299, "Plush burgundy velvet mini shift dress for winter celebrations."),
        ("Sage Green Linen Tiered Midi Dress", "Westside", "Green", 1599, "Relaxed linen-blend tiered dress with side seam pockets."),
        ("Lavender Smocked Puff-Sleeve Dress", "Berrylush", "Purple", 1199, "Playful smocked-bodice skater dress in pastel lilac."),
        ("Beige Belted Trench Style Dress", "Mango", "Beige", 3199, "Double-breasted structured midi dress inspired by classic trenches."),
        ("Coral Tropical Print Resort Maxi Dress", "Global Desi", "Pink", 1899, "Vibrant holiday-ready resort dress in breathable rayon."),
        ("Charcoal Grey Tailored Sheath Dress", "Allen Solly", "Grey", 2099, "Boardroom-ready structured knee-length sheath dress."),
        ("Black Sequined Cocktail Mini Dress", "Forever New", "Black", 3499, "Sparkling evening mini dress with comfortable satin lining."),
        ("Sky Blue Chambray Tie-Waist Dress", "Roadster", "Blue", 1299, "Casual soft denim shirt-dress with roll-tab sleeves."),
    ]
    for name, brand, colour, price, desc in dresses:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "Dresses",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    # --- 6. ACCESSORIES (18 products) ---
    accessories = [
        ("Chronograph Black Dial Stainless Watch", "Fossil", "Black", 7495, "44mm stainless steel chronograph watch with mineral crystal glass."),
        ("Minimalist Silver Mesh Analog Watch", "Titan", "Grey", 3499, "Slim contemporary dress watch with adjustable Milanese strap."),
        ("Classic Black Genuine Leather Belt", "Louis Philippe", "Black", 1299, "Reversible formal leather belt with brushed gunmetal buckle."),
        ("Tan Brown Textured Leather Wallet", "Woodland", "Brown", 1199, "RFID-protected bi-fold wallet with 6 card slots and coin pocket."),
        ("Polarized Black Wayfarer Sunglasses", "Ray-Ban", "Black", 5490, "100% UV-protected iconic acetate frame sunglasses."),
        ("Aviator Gold-Frame Green Lens Sunglasses", "Fastrack", "Green", 1499, "Lightweight metal aviators with glare-reducing tinted lenses."),
        ("Matte Black Laptop Commuter Backpack", "Wildcraft", "Black", 1799, "Water-resistant 28L backpack with padded 15.6-inch laptop sleeve."),
        ("Beige Structured Tote Handbag", "Lavie", "Beige", 1999, "Spacious faux-leather work tote with zip closure and inner organizer."),
        ("Navy Blue Sports Duffel Gym Bag", "Puma", "Navy", 1599, "Durable training duffel with separate ventilated shoe compartment."),
        ("Jet Black Embroidered Baseball Cap", "Nike", "Black", 1095, "Curved-brim cotton twill cap with adjustable back strap."),
        ("Rose Gold Minimalist Pendant Necklace", "Giva", "Pink", 1699, "925 sterling silver rose-gold plated solitaire pendant with chain."),
        ("Burgundy Silk Printed Pocket Square & Tie Set", "Van Heusen", "Maroon", 999, "Coordinated woven silk necktie and pocket square gift box."),
        ("Brown Woven Leather Braided Belt", "Roadster", "Brown", 699, "Casual no-hole braided leather belt for chinos and denim."),
        ("White Athletic Crew Socks (Pack of 3)", "Adidas", "White", 599, "Cushioned cotton-rich arch-support crew socks."),
        ("Olive Green Canvas Messenger Sling Bag", "HRX", "Green", 1149, "Compact crossbody organizer bag for everyday essentials."),
        ("Black Leather Passport & Travel Organizer", "Da Milano", "Black", 2499, "Handcrafted Italian-leather travel wallet with boarding pass sleeve."),
        ("Pastel Blue Floral Silk Scarf", "Mango", "Blue", 899, "Lightweight square satin-finish scarf for versatile styling."),
        ("Gold-Toned Hoop Earrings Set", "Accessorize", "Yellow", 799, "Set of three lightweight hypoallergenic everyday hoop earrings."),
    ]
    for name, brand, colour, price, desc in accessories:
        catalog.append(
            {
                "name": name,
                "brand": brand,
                "category": "Accessories",
                "colour": colour,
                "price": Decimal(f"{price}.00"),
                "description": desc,
            }
        )

    assert len(catalog) == 108, f"Expected 108 products, got {len(catalog)}"
    return catalog


def build_customers() -> list[dict]:
    """Build 25 realistic Indian customer profiles."""
    return [
        # Customer #1: Default sample development account
        {"name": "Aarav Sharma", "email": "aarav.sharma@example.com", "phone": "+91-9876543201", "city": "Bengaluru", "delivery_address": "Flat 402, Prestige Park View, Indiranagar, Bengaluru 560038"},
        {"name": "Ananya Iyer", "email": "ananya.iyer@example.com", "phone": "+91-9876543202", "city": "Mumbai", "delivery_address": "12B Sea Breeze Apartments, Bandra West, Mumbai 400050"},
        {"name": "Rohan Verma", "email": "rohan.verma@example.com", "phone": "+91-9876543203", "city": "Delhi", "delivery_address": "House 18, Block C, Greater Kailash 1, New Delhi 110048"},
        {"name": "Priya Nair", "email": "priya.nair@example.com", "phone": "+91-9876543204", "city": "Kochi", "delivery_address": "Villa 7, Marine Drive Enclave, Ernakulam, Kochi 682031"},
        {"name": "Vikram Reddy", "email": "vikram.reddy@example.com", "phone": "+91-9876543205", "city": "Hyderabad", "delivery_address": "Plot 45, Jubilee Hills Road 36, Hyderabad 500033"},
        {"name": "Sneha Kulkarni", "email": "sneha.kulkarni@example.com", "phone": "+91-9876543206", "city": "Pune", "delivery_address": "Flat 804, Amanora Park Town, Hadapsar, Pune 411028"},
        {"name": "Karthik Subramanian", "email": "karthik.s@example.com", "phone": "+91-9876543207", "city": "Chennai", "delivery_address": "No. 22, 2nd Cross Street, Adyar, Chennai 600020"},
        {"name": "Meera Banerjee", "email": "meera.banerjee@example.com", "phone": "+91-9876543208", "city": "Kolkata", "delivery_address": "Flat 3A, South City Residency, Prince Anwar Shah Rd, Kolkata 700068"},
        {"name": "Aditya Joshi", "email": "aditya.joshi@example.com", "phone": "+91-9876543209", "city": "Ahmedabad", "delivery_address": "B-201, Bakeri City, Satellite Road, Ahmedabad 380015"},
        {"name": "Kavya Menon", "email": "kavya.menon@example.com", "phone": "+91-9876543210", "city": "Bengaluru", "delivery_address": "No. 14, 5th Main, Koramangala 4th Block, Bengaluru 560034"},
        {"name": "Siddharth Malhotra", "email": "siddharth.m@example.com", "phone": "+91-9876543211", "city": "Gurugram", "delivery_address": "Tower 9, DLF Phase 4, Sector 28, Gurugram 122009"},
        {"name": "Divya Kapoor", "email": "divya.kapoor@example.com", "phone": "+91-9876543212", "city": "Chandigarh", "delivery_address": "House 114, Sector 19A, Chandigarh 160019"},
        {"name": "Arjun Deshmukh", "email": "arjun.deshmukh@example.com", "phone": "+91-9876543213", "city": "Pune", "delivery_address": "A-503, Blue Ridge Township, Hinjewadi, Pune 411057"},
        {"name": "Neha Agarwal", "email": "neha.agarwal@example.com", "phone": "+91-9876543214", "city": "Jaipur", "delivery_address": "Plot 62, Malviya Nagar Sector 4, Jaipur 302017"},
        {"name": "Rahul Chatterjee", "email": "rahul.chatterjee@example.com", "phone": "+91-9876543215", "city": "Kolkata", "delivery_address": "Block CF-112, Salt Lake Sector 1, Kolkata 700064"},
        {"name": "Pooja Patel", "email": "pooja.patel@example.com", "phone": "+91-9876543216", "city": "Surat", "delivery_address": "401, Vesu Skyline Heights, VIP Road, Surat 395007"},
        {"name": "Nikhil Gupta", "email": "nikhil.gupta@example.com", "phone": "+91-9876543217", "city": "Noida", "delivery_address": "Flat 1102, ATS One Hamlet, Sector 104, Noida 201304"},
        {"name": "Riya Sen", "email": "riya.sen@example.com", "phone": "+91-9876543218", "city": "Mumbai", "delivery_address": "Flat 602, Hiranandani Gardens, Powai, Mumbai 400076"},
        {"name": "Varun Krishnan", "email": "varun.krishnan@example.com", "phone": "+91-9876543219", "city": "Chennai", "delivery_address": "No. 9, Boat Club Road, RA Puram, Chennai 600028"},
        {"name": "Ishita Bose", "email": "ishita.bose@example.com", "phone": "+91-9876543220", "city": "Hyderabad", "delivery_address": "Flat 504, My Home Bhooja, HITEC City, Hyderabad 500081"},
        {"name": "Manish Tiwari", "email": "manish.tiwari@example.com", "phone": "+91-9876543221", "city": "Lucknow", "delivery_address": "3/45, Gomti Nagar Extension, Lucknow 226010"},
        {"name": "Tanvi Rao", "email": "tanvi.rao@example.com", "phone": "+91-9876543222", "city": "Bengaluru", "delivery_address": "Flat 705, Brigade Metropolis, Whitefield, Bengaluru 560048"},
        {"name": "Deepak Yadav", "email": "deepak.yadav@example.com", "phone": "+91-9876543223", "city": "Indore", "delivery_address": "Plot 19, Vijay Nagar Scheme 54, Indore 452010"},
        {"name": "Shruti Mehta", "email": "shruti.mehta@example.com", "phone": "+91-9876543224", "city": "Mumbai", "delivery_address": "901, Oberoi Splendor, Jogeshwari East, Mumbai 400060"},
        {"name": "Pranav Kulkarni", "email": "pranav.kulkarni@example.com", "phone": "+91-9876543225", "city": "Nagpur", "delivery_address": "House 27, Dharampeth Extension, Nagpur 440010"},
    ]


def seed_database(force: bool = False) -> dict[str, int]:
    """
    Populate all 8 PostgreSQL tables with realistic Myntra shopping data.

    Returns a dictionary of final row counts for each table.
    """
    init_database(reset=force)

    with create_session() as db:
        existing_products = db.scalar(select(func.count(Product.product_id))) or 0
        if existing_products > 0 and not force:
            print(
                f"[seed] Database already contains {existing_products} products. "
                "Skipping seed (use --force to reset and re-seed)."
            )
            return _collect_counts(db)

        # ------------------------------------------------------------------
        # 1. Seed 108 Products + 450+ Product Variants
        # ------------------------------------------------------------------
        catalog_specs = build_product_catalog()
        products: list[Product] = []
        for spec in catalog_specs:
            product = Product(
                name=spec["name"],
                brand=spec["brand"],
                category=spec["category"],
                price=spec["price"],
                colour=spec["colour"],
                description=spec["description"],
                image_url=CATEGORY_IMAGE_URLS[spec["category"]],
            )
            db.add(product)
            products.append(product)

        db.flush()  # Assigns product_id to every product before creating variants

        variants: list[ProductVariant] = []
        for idx, product in enumerate(products):
            sizes = CATEGORY_SIZES[product.category]
            for s_idx, size in enumerate(sizes):
                # Ensure our flagship Black formal shirts under ₹1500 always have size 40 in stock
                if product.category == "Shirts" and product.colour == "Black" and size == "40":
                    stock = 1 if idx == 4 else RNG.randint(6, 18)  # Make one black shirt stock=1 for last-piece testing!
                elif (idx + s_idx) % 13 == 0:
                    stock = 0  # Realistic out-of-stock sizes
                elif (idx + s_idx) % 11 == 0:
                    stock = 1  # Last-piece variants for concurrency testing
                else:
                    stock = RNG.randint(3, 25)

                variant = ProductVariant(
                    product_id=product.product_id,
                    size=size,
                    stock=stock,
                )
                db.add(variant)
                variants.append(variant)

        db.flush()

        # Map product_id -> list of available sizes (stock > 0) for realistic orders
        variants_by_product: dict[int, list[ProductVariant]] = {}
        for v in variants:
            variants_by_product.setdefault(v.product_id, []).append(v)

        # ------------------------------------------------------------------
        # 2. Seed 25 Customers
        # ------------------------------------------------------------------
        customers: list[Customer] = []
        for c_spec in build_customers():
            customer = Customer(**c_spec)
            db.add(customer)
            customers.append(customer)

        db.flush()

        # ------------------------------------------------------------------
        # 3. Seed 48 Orders + Realistic Order Items + 6 Return Records
        # ------------------------------------------------------------------
        now = datetime.now(timezone.utc)

        # Deterministic schedule of 48 orders ensuring rich test scenarios:
        # - Orders 0..3 belong to Customer #1 (Aarav) covering:
        #     * DELIVERED 5 days ago (eligible for return)
        #     * DELIVERED 25 days ago (expired return window > 15 days)
        #     * SHIPPED 2 days ago (active tracking)
        #     * DELIVERED 8 days ago (already has a return request)
        order_blueprints: list[tuple[int, str, int, int | None]] = [
            # (customer_index, status, created_days_ago, delivered_days_ago)
            (0, "DELIVERED", 10, 5),
            (0, "DELIVERED", 30, 25),
            (0, "SHIPPED", 2, None),
            (0, "RETURNED", 14, 8),
        ]

        status_cycle = [
            "DELIVERED",
            "DELIVERED",
            "DELIVERED",
            "SHIPPED",
            "CONFIRMED",
            "PLACED",
            "CANCELLED",
            "RETURNED",
        ]

        # Generate 44 more orders across all 25 customers (total = 48 orders)
        for i in range(44):
            cust_idx = (i + 1) % len(customers)
            status = status_cycle[i % len(status_cycle)]
            if status in ("DELIVERED", "RETURNED"):
                # Mix of recent deliveries (<=15 days) and older deliveries (>15 days)
                delivered_ago = RNG.randint(2, 12) if i % 2 == 0 else RNG.randint(18, 40)
                created_ago = delivered_ago + RNG.randint(3, 6)
            elif status == "SHIPPED":
                created_ago = RNG.randint(2, 5)
                delivered_ago = None
            elif status in ("CONFIRMED", "PLACED"):
                created_ago = RNG.randint(0, 2)
                delivered_ago = None
            else:  # CANCELLED
                created_ago = RNG.randint(5, 20)
                delivered_ago = None

            order_blueprints.append((cust_idx, status, created_ago, delivered_ago))

        orders: list[Order] = []
        returnable_orders: list[Order] = []

        for cust_idx, status, created_ago, delivered_ago in order_blueprints:
            customer = customers[cust_idx]
            created_at = now - timedelta(days=created_ago, hours=RNG.randint(1, 12))
            delivered_at = (
                now - timedelta(days=delivered_ago, hours=RNG.randint(0, 6))
                if delivered_ago is not None
                else None
            )

            # Pick 1 to 3 distinct products for this order
            item_count = RNG.randint(1, 3)
            chosen_products = RNG.sample(products, k=item_count)

            order = Order(
                customer_id=customer.customer_id,
                status=status,
                total=Decimal("0.00"),
                delivery_address=customer.delivery_address,
                created_at=created_at,
                delivered_at=delivered_at,
            )
            db.add(order)
            db.flush()

            running_total = Decimal("0.00")
            for prod in chosen_products:
                prod_variants = variants_by_product[prod.product_id]
                chosen_variant = RNG.choice(prod_variants)
                qty = RNG.randint(1, 2)
                unit_price = prod.price

                order_item = OrderItem(
                    order_id=order.order_id,
                    product_id=prod.product_id,
                    size=chosen_variant.size,
                    quantity=qty,
                    price=unit_price,
                )
                db.add(order_item)
                running_total += unit_price * qty

            order.total = running_total
            orders.append(order)

            if status == "RETURNED":
                returnable_orders.append(order)

        db.flush()

        # ------------------------------------------------------------------
        # 4. Seed Return Records (on RETURNED orders)
        # ------------------------------------------------------------------
        return_reasons = [
            "Size runs slightly tight across the shoulders",
            "Colour appeared darker than shown in product photos",
            "Fabric feel did not match expectations",
            "Ordered wrong size by mistake",
            "Fit was looser than expected around the waist",
            "Stitching defect near the hem",
        ]
        return_statuses = ["APPROVED", "PICKED_UP", "REFUNDED", "REQUESTED", "APPROVED", "REFUNDED"]

        for idx, ret_order in enumerate(returnable_orders[:6]):
            ret = ReturnRequest(
                order_id=ret_order.order_id,
                reason=return_reasons[idx % len(return_reasons)],
                status=return_statuses[idx % len(return_statuses)],
                created_at=(ret_order.delivered_at or now) + timedelta(days=2),
            )
            db.add(ret)

        # ------------------------------------------------------------------
        # 5. Seed 3 Active Sample Carts (for Customers #2, #3, #4)
        # ------------------------------------------------------------------
        for cust_idx in (1, 2, 3):
            cart = Cart(customer_id=customers[cust_idx].customer_id)
            db.add(cart)
            db.flush()

            sample_products = RNG.sample(products, k=2)
            for prod in sample_products:
                in_stock = [v for v in variants_by_product[prod.product_id] if v.stock > 0]
                chosen_v = in_stock[0] if in_stock else variants_by_product[prod.product_id][0]
                db.add(
                    CartItem(
                        cart_id=cart.cart_id,
                        product_id=prod.product_id,
                        size=chosen_v.size,
                        quantity=1,
                    )
                )

        db.commit()
        counts = _collect_counts(db)
        print("[seed] Successfully seeded PostgreSQL database!")
        for table_name, count in counts.items():
            print(f"       - {table_name:18s}: {count}")
        return counts


def _collect_counts(db) -> dict[str, int]:
    """Return exact row counts for all 8 Day 1 tables."""
    return {
        "products": db.scalar(select(func.count(Product.product_id))) or 0,
        "product_variants": db.scalar(select(func.count(ProductVariant.variant_id))) or 0,
        "customers": db.scalar(select(func.count(Customer.customer_id))) or 0,
        "carts": db.scalar(select(func.count(Cart.cart_id))) or 0,
        "cart_items": db.scalar(select(func.count(CartItem.cart_item_id))) or 0,
        "orders": db.scalar(select(func.count(Order.order_id))) or 0,
        "order_items": db.scalar(select(func.count(OrderItem.order_item_id))) or 0,
        "returns": db.scalar(select(func.count(ReturnRequest.return_id))) or 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed PostgreSQL with sample Myntra shopping data.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Drop, recreate, and re-seed all tables from scratch.",
    )
    args = parser.parse_args()
    seed_database(force=args.force)


if __name__ == "__main__":
    main()
