import os
import pandas as pd

BASE_DIR = os.path.join(os.path.dirname(__file__), 'data')
books_path = os.path.join(BASE_DIR, 'Books.csv')
ratings_path = os.path.join(BASE_DIR, 'Ratings.csv')
users_path = os.path.join(BASE_DIR, 'Users.csv')

print('Reading files...')
books_df = pd.read_csv(books_path, low_memory=False)
ratings_df = pd.read_csv(ratings_path)
users_df = pd.read_csv(users_path)

print('\nBasic counts:')
print('  Ratings rows:', len(ratings_df))
print('  Unique users:', ratings_df['User-ID'].nunique())
print('  Unique ISBNs :', ratings_df['ISBN'].nunique())
print('  Books rows   :', len(books_df))
print('  Users rows   :', len(users_df))

# rating stats
ratings_df['Book-Rating'] = pd.to_numeric(ratings_df['Book-Rating'], errors='coerce')
print('\nRating value range and counts:')
print('  min', ratings_df['Book-Rating'].min(), 'max', ratings_df['Book-Rating'].max())
print(ratings_df['Book-Rating'].value_counts().sort_index())

# counts per user/book
user_counts = ratings_df['User-ID'].value_counts()
book_counts = ratings_df['ISBN'].value_counts()

print('\nUser counts stats:')
print(user_counts.describe())
print('\nTop 10 users by #ratings:')
print(user_counts.head(10))

print('\nBook counts stats:')
print(book_counts.describe())
print('\nTop 10 books by #ratings (ISBN : count):')
print(book_counts.head(10))

# Apply app filters
MIN_USER_RATINGS = 200
MIN_BOOK_RATINGS = 50
active_users = user_counts[user_counts > MIN_USER_RATINGS].index
popular_books_isbns = book_counts[book_counts > MIN_BOOK_RATINGS].index

print('\nFilters used in app:')
print('  MIN_USER_RATINGS =', MIN_USER_RATINGS)
print('  MIN_BOOK_RATINGS =', MIN_BOOK_RATINGS)
print('  Users with > MIN_USER_RATINGS:', len(active_users))
print('  Books with > MIN_BOOK_RATINGS  :', len(popular_books_isbns))

filtered_ratings = ratings_df[(ratings_df['User-ID'].isin(active_users)) & (ratings_df['ISBN'].isin(popular_books_isbns))]
print('  Records after filtering:', len(filtered_ratings))

# Also show alternative thresholds
print('\nAlternative thresholds:')
for u_thresh in [100, 50, 20, 10]:
    ua = (user_counts > u_thresh).sum()
    print(f'  Users with > {u_thresh}:', ua)
for b_thresh in [100, 50, 20, 10]:
    ba = (book_counts > b_thresh).sum()
    print(f'  Books with > {b_thresh}:', ba)

print('\nSample popular books (top 20 titles by rating count):')
merged = ratings_df.merge(books_df, on='ISBN', how='left')
book_stats = merged.groupby('Book-Title').agg({'Book-Rating':['count','mean']}).reset_index()
book_stats.columns = ['Book-Title','Rating_Count','Mean_Rating']
print(book_stats.sort_values('Rating_Count',ascending=False).head(20))

print('\nDone.')
