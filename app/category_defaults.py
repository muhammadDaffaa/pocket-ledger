DEFAULT_CATEGORIES = (
    ("Salary", "INCOME", ""),
    ("Core Living", "EXPENSE", "Rent, WiFi, Electric, Gas, Water, IPL"),
    ("Food", "EXPENSE", "Breakfast, Lunch, Dinner, Water"),
    ("Groceries", "EXPENSE", "Daily, Monthly"),
    ("Transport", "EXPENSE", "Gasoline, Grab/Gojek, Parking, Toll"),
    ("Lifestyle", "EXPENSE", "Subscription, Hobby, Hanging Out"),
    ("Obligation", "EXPENSE", "Tax, Administration, Debt"),
    ("Health", "EXPENSE", "Doctor, Medicine, Vitamin"),
    (
        "Financial Allocation",
        "EXPENSE",
        "Finance-related allocation expense only. Transfers to Reserved Assets are not expenses.",
    ),
    ("Future / Sinking Fund", "EXPENSE", "Annual Tax, Vehicle Maintenance"),
    ("Baby Needs", "EXPENSE", "Diapers, Milk, Vaccine"),
    ("Charity", "EXPENSE", "Donation, Infaq, Sodaqoh, Parents"),
)

CATEGORY_GUIDANCE = {
    (name, tx_type): guidance
    for name, tx_type, guidance in DEFAULT_CATEGORIES
    if guidance
}