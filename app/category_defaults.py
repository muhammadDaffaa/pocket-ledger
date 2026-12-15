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
        "ALLOCATION",
        "Saving allocation. Transfers into linked saving accounts fill this budget; not an expense.",
    ),
    (
        "Future / Sinking Fund",
        "ALLOCATION",
        "Annual Tax, Vehicle Maintenance. Link a saving account so transfers fill this budget.",
    ),
    ("Baby Needs", "EXPENSE", "Diapers, Milk, Vaccine"),
    ("Charity", "EXPENSE", "Donation, Infaq, Sodaqoh, Parents"),
)

CATEGORY_GUIDANCE = {
    (name, tx_type): guidance
    for name, tx_type, guidance in DEFAULT_CATEGORIES
    if guidance
}