import pandas as pd

# Read existing ratings
ratings_df = pd.read_csv('BE/data/Ratings.csv')

# Top popular ISBNs
top_isbns = ['0971880107', '0316666343', '0385504209', '0060928336', '0312195516', '044023722X', '0679781587', '0142001740', '067976402X', '0671027360', '0446672211', '0590354X']

# Create ratings for 5 new users
new_ratings = []
for user_id in range(999001, 999006):
    # Each new user rates 12 top books with different ratings
    for i, isbn in enumerate(top_isbns):
        rating = (i % 5) + 6  # Ratings 6-10
        new_ratings.append({'User-ID': user_id, 'ISBN': isbn, 'Book-Rating': rating})

new_ratings_df = pd.DataFrame(new_ratings)

# Append to existing ratings
combined_df = pd.concat([ratings_df, new_ratings_df], ignore_index=True)

# Save back
combined_df.to_csv('BE/data/Ratings.csv', index=False)

print(f"✓ Thêm {len(new_ratings)} rating cho 5 user mới (999001-999005)")
print(f"Tổng ratings hiện tại: {len(combined_df)}")
print("\nUser mới:")
for uid in range(999001, 999006):
    count = len(new_ratings_df[new_ratings_df['User-ID'] == uid])
    print(f"  - {uid}: {count} ratings")
