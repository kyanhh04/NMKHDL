from flask import Flask, jsonify
import os
from flask_cors import CORS
import pandas as pd
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD
from scipy.sparse import csr_matrix

# 1. Khởi tạo ứng dụng Flask
app = Flask(__name__)
CORS(app)

print("Đang tải và tiền xử lý dữ liệu...")

# =========================
# 2. Đọc dữ liệu & tiền xử lý CHUẨN
# =========================

# Use paths relative to this script file so running from project root still works
BASE_DIR = os.path.join(os.path.dirname(__file__), 'data')
books_path = os.path.join(BASE_DIR, 'Books.csv')
ratings_path = os.path.join(BASE_DIR, 'Ratings.csv')
users_path = os.path.join(BASE_DIR, 'Users.csv')

books_df = pd.read_csv(books_path, low_memory=False)
ratings_df = pd.read_csv(ratings_path)

# Chuẩn hóa cột rating và lọc sạch
ratings_df['Book-Rating'] = pd.to_numeric(ratings_df['Book-Rating'], errors='coerce')
ratings_df = ratings_df.dropna(subset=['Book-Rating'])
ratings_df = ratings_df[ratings_df['Book-Rating'] > 0]

print("-> Thống kê rating gốc:")
print(ratings_df['Book-Rating'].describe())

# Lưu lại min/max để dùng cho clip sau này
rating_min = ratings_df['Book-Rating'].min()
rating_max = ratings_df['Book-Rating'].max()
print(f"-> Range rating gốc: [{rating_min}, {rating_max}]")

# Lọc user/sách để giảm độ thưa (giống eval + app cũ)
user_counts = ratings_df["User-ID"].value_counts()
book_counts = ratings_df["ISBN"].value_counts()

MIN_USER_RATINGS = int(os.getenv("MIN_USER_RATINGS", "50"))
MIN_BOOK_RATINGS = int(os.getenv("MIN_BOOK_RATINGS", "10"))

active_users = user_counts[user_counts > MIN_USER_RATINGS].index
popular_books_isbns = book_counts[book_counts > MIN_BOOK_RATINGS].index

filtered_ratings = ratings_df[
    (ratings_df["User-ID"].isin(active_users)) &
    (ratings_df["ISBN"].isin(popular_books_isbns))
].copy()

if filtered_ratings.empty:
    print("Cảnh báo: filtered_ratings trống, dùng toàn bộ ratings_df.")
    filtered_ratings = ratings_df.copy()
    active_users = filtered_ratings["User-ID"].unique()
    popular_books_isbns = filtered_ratings["ISBN"].unique()

print(f"-> Số bản ghi sau khi lọc: {len(filtered_ratings)}")
print(f"   - Số user active : {len(active_users)}")
print(f"   - Số sách popular: {len(popular_books_isbns)}")

# =========================
# 3. Matrix Factorization (SVD với user-mean centering)
# =========================

print("-> Đang tạo ma trận tiện ích từ filtered_ratings...")

utility_matrix = filtered_ratings.pivot_table(
    index="User-ID",
    columns="ISBN",
    values="Book-Rating"
)

print(f"   - Số user (hàng): {utility_matrix.shape[0]}")
print(f"   - Số sách (cột) : {utility_matrix.shape[1]}")

# Tính mean rating theo từng user (bỏ qua NaN)
user_means = utility_matrix.mean(axis=1)

print("-> Một vài thống kê về mean của user:")
print(user_means.describe())

# Center: rating - user_mean; ô NaN (chưa rating) xem như 0 lệch
utility_centered = utility_matrix.sub(user_means, axis=0)
utility_centered_filled = utility_centered.fillna(0)

# Chuyển sang sparse cho SVD
utility_matrix_sparse = csr_matrix(utility_centered_filled.values)

N_COMPONENTS = 40

# TruncatedSVD yêu cầu n_components < min(n_samples, n_features).
# Nếu dữ liệu quá ít (ví dụ chỉ có vài sách hoặc user), ta sẽ tự động
# giảm n_components hoặc bỏ qua SVD và fallback về user mean.
rows, cols = utility_matrix_sparse.shape
max_possible = min(rows, cols) - 1

if max_possible < 1:
    print(f"WARNING: Không đủ dữ liệu cho SVD (shape={utility_matrix_sparse.shape}). Sử dụng user-mean fallback.")
    # Dự đoán đơn giản: mỗi user được gợi ý theo mean của họ cho các sách chưa đánh giá
    predicted_ratings_df = utility_matrix.copy().fillna(user_means, axis=0)
else:
    n_components = min(N_COMPONENTS, max_possible)
    print(f"-> Đang train mô hình TruncatedSVD (n_components = {n_components})...")

    svd = TruncatedSVD(n_components=n_components, random_state=42)
    svd.fit(utility_matrix_sparse)

    user_factors = svd.transform(utility_matrix_sparse)
    item_factors = svd.components_

    # Reconstruct phần lệch so với mean user
    pred_centered = np.dot(user_factors, item_factors)

    # Cộng lại mean user để quay về thang rating gốc
    predicted_ratings_matrix = pred_centered + user_means.values.reshape(-1, 1)

    predicted_ratings_df = pd.DataFrame(
        predicted_ratings_matrix,
        index=utility_matrix.index,    # User-ID
        columns=utility_matrix.columns # ISBN
    )

    print("-> Huấn luyện SVD xong. Thống kê nhanh về ma trận dự đoán (TRƯỚC khi clip):")
    print(f"   Min pred (raw):  {predicted_ratings_df.values.min():.4f}")
    print(f"   Max pred (raw):  {predicted_ratings_df.values.max():.4f}")
    print(f"   Mean pred (raw): {predicted_ratings_df.values.mean():.4f}")

    # Clip về đúng khoảng rating gốc để an toàn
    predicted_ratings_df = predicted_ratings_df.clip(lower=rating_min, upper=rating_max)

    print("-> Sau khi clip về range rating gốc:")
    print(f"   Min pred (clip):  {predicted_ratings_df.values.min():.4f}")
    print(f"   Max pred (clip):  {predicted_ratings_df.values.max():.4f}")
    print(f"   Mean pred (clip): {predicted_ratings_df.values.mean():.4f}")

# =========================
# 4. Content-Based Filtering (TF-IDF)
# =========================

popular_books_df = books_df[books_df["ISBN"].isin(popular_books_isbns)].copy()
books_content_df = popular_books_df.drop_duplicates(subset="Book-Title").copy()
books_content_df = books_content_df.reset_index(drop=True)

books_content_df["Book-Author"] = books_content_df["Book-Author"].fillna("")
books_content_df["Content"] = (
    books_content_df["Book-Title"] + " " + books_content_df["Book-Author"]
)

tfidf = TfidfVectorizer(stop_words="english")
tfidf_matrix = tfidf.fit_transform(books_content_df["Content"])
content_similarity = cosine_similarity(tfidf_matrix, tfidf_matrix)

book_title_to_index = pd.Series(
    books_content_df.index,
    index=books_content_df["Book-Title"]
).drop_duplicates()
# Also map ISBN -> index so we can lookup by ISBN reliably
book_isbn_to_index = pd.Series(
    books_content_df.index,
    index=books_content_df["ISBN"]
).drop_duplicates()

print("Dữ liệu đã sẵn sàng!")

# =========================
# 5. Các hàm gợi ý
# =========================

def get_popular_books(num_books=10):
    ratings_to_use = filtered_ratings
    if ratings_to_use.empty:
        print("DEBUG: filtered_ratings trống, dùng toàn bộ ratings_df cho get_popular_books.")
        ratings_to_use = ratings_df.copy()

    book_ratings = ratings_to_use.merge(books_df, on="ISBN")
    book_stats = (
        book_ratings
        .groupby("Book-Title")
        .agg({"Book-Rating": ["count", "mean"]})
        .reset_index()
    )
    book_stats.columns = ["Book-Title", "Rating_Count", "Mean_Rating"]
    
    if book_stats.empty:
        return []

    popular_books_stats = book_stats[book_stats["Rating_Count"] >= 50]
    
    if popular_books_stats.empty:
        print("DEBUG: Không có sách nào >= 50 rating, hạ ngưỡng xuống 10.")
        popular_books_stats = book_stats[book_stats["Rating_Count"] >= 10]

    top_books = (
        popular_books_stats
        .sort_values("Mean_Rating", ascending=False)
        .head(num_books)
    )
    result = (
        books_df[books_df["Book-Title"].isin(top_books["Book-Title"])]
        .drop_duplicates("Book-Title")
    )
    return result.to_dict(orient="records")


def recommend_content_based(isbn, num_recommendations=5):
    book_data = books_df[books_df["ISBN"] == isbn]
    if book_data.empty:
        return {"error": f"Không tìm thấy sách với ISBN: {isbn}"}
    # Prefer direct ISBN -> index mapping (handles duplicate titles)
    if isbn not in book_isbn_to_index:
        # fallback to matching by title if ISBN not present in the content subset
        book_title = book_data["Book-Title"].values[0]
        if book_title not in book_title_to_index:
            return {"error": f"Không tìm thấy sách '{book_title}' trong dữ liệu nội dung."}
        book_idx = book_title_to_index[book_title]
    else:
        book_idx = book_isbn_to_index[isbn]
    sim_scores = list(enumerate(content_similarity[book_idx]))
    sim_scores = sorted(sim_scores, key=lambda x: x[1], reverse=True)
    similar_book_indices = [i[0] for i in sim_scores[1: num_recommendations + 1]]
    recommended_books = books_content_df.iloc[similar_book_indices]
    return recommended_books.to_dict(orient="records")


# 5.3. Gợi ý theo Matrix Factorization (SVD) 
def recommend_matrix_factorization(user_id, num_recommendations=5):
    if user_id not in predicted_ratings_df.index:
        return get_popular_books(num_recommendations)

    user_predictions = predicted_ratings_df.loc[user_id]

    # Các sách đã đọc (có rating trong utility_matrix)
    if user_id in utility_matrix.index:
        read_isbns = utility_matrix.loc[user_id][utility_matrix.loc[user_id] > 0].index
    else:
        read_isbns = []

    # Loại bỏ sách đã đọc
    recommendations = user_predictions.drop(read_isbns, errors="ignore")
    # Sắp xếp giảm dần theo rating dự đoán
    top_recommendations = recommendations.sort_values(ascending=False).head(num_recommendations)
    recommended_isbns = top_recommendations.index.tolist()

    if not recommended_isbns:
        return get_popular_books(num_recommendations)

    # Lọc sách từ books_df và giữ đúng thứ tự
    result_df = books_df[books_df['ISBN'].isin(recommended_isbns)].copy()
    final_result = result_df.set_index('ISBN').reindex(recommended_isbns).dropna().reset_index()
    
    if final_result.empty:
        print(f"DEBUG: Các ISBN được gợi ý không có trong books_df. Fallback về sách phổ biến.")
        return get_popular_books(num_recommendations)

    return final_result.to_dict(orient="records")


# 5.4. Gợi ý Hybrid "thật sự" chỉ với User-ID
def recommend_hybrid(user_id, num_recommendations=10, w_mf=0.6, w_content=0.4):
    if user_id not in predicted_ratings_df.index:
        return get_popular_books(num_recommendations)

    mf_recs = recommend_matrix_factorization(user_id, num_recommendations * 2)
    if isinstance(mf_recs, dict) or not mf_recs:
        return get_popular_books(num_recommendations)
    
    # MF score: dùng thứ tự vị trí làm điểm
    mf_scores = {
        book["ISBN"]: (num_recommendations * 2 - idx)
        for idx, book in enumerate(mf_recs)
        if "ISBN" in book
    }

    # Lấy các sách user rating cao để làm "anchor" cho content-based
    user_ratings = utility_matrix.loc[user_id].dropna()
    # Use user's top-N rated books as anchors (more robust than fixed threshold)
    if not user_ratings.empty:
        highly_rated_isbns = user_ratings.sort_values(ascending=False).head(5).index
    else:
        highly_rated_isbns = []

    content_scores = {}
    for anchor_isbn in highly_rated_isbns:
        cb_recs = recommend_content_based(anchor_isbn, num_recommendations=5)
        if isinstance(cb_recs, list):
            for book in cb_recs:
                if "ISBN" in book:
                    content_scores[book["ISBN"]] = content_scores.get(book["ISBN"], 0) + 1

    final_scores = {}
    for b_isbn, score in mf_scores.items():
        final_scores[b_isbn] = final_scores.get(b_isbn, 0) + w_mf * score

    for b_isbn, score in content_scores.items():
        final_scores[b_isbn] = final_scores.get(b_isbn, 0) + w_content * score

    if not final_scores:
        return get_popular_books(num_recommendations)

    sorted_isbns = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)
    top_isbns = [isbn for isbn, _ in sorted_isbns[:num_recommendations]]

    result_df = books_df[books_df['ISBN'].isin(top_isbns)].copy()
    final_result = result_df.set_index('ISBN').reindex(top_isbns).dropna().reset_index()

    if final_result.empty:
        print(f"DEBUG: Các ISBN được gợi ý không có trong books_df. Fallback về sách phổ biến.")
        return get_popular_books(num_recommendations)

    return final_result.to_dict(orient="records")


# =========================
# 6. Các route API
# =========================

@app.route("/")
def home():
    return """
    <h1>API Gợi ý Sách (Phiên bản Tối giản + SVD cải tiến)</h1>
    <p><a href="/api/recommend/popular">Gợi ý sách phổ biến (Top 10)</a></p>
    <p><a href="/api/users/active">Xem danh sách User-ID hợp lệ để test</a></p>
    
    <h3>Gợi ý cho người dùng (dùng User-ID):</h3>
    <ul>
        <li><a href="/api/recommend/matrix/276729">Matrix Factorization (SVD)</a></li>
        <li><a href="/api/recommend/hybrid/276729">Gợi ý Hybrid (Kết hợp MF và Nội dung từ Profile)</a></li>
    </ul>
    
    <h3>Gợi ý dựa trên nội dung:</h3>
    <p>Để gợi ý dựa trên nội dung, truy cập: <code>/api/recommend/content/&lt;isbn&gt;</code></p>
    """

@app.route("/api/recommend/popular")
def api_recommend_popular():
    recommendations = get_popular_books(num_books=10)
    return jsonify(recommendations)

@app.route("/api/users/active")
def get_active_users():
    valid_user_ids = utility_matrix.index.tolist()
    return jsonify(valid_user_ids)

@app.route("/api/recommend/content/<isbn>")
def api_recommend_content(isbn):
    recommendations = recommend_content_based(isbn, num_recommendations=5)
    return jsonify(recommendations)

@app.route("/api/recommend/matrix/<int:user_id>")
def api_recommend_matrix(user_id):
    recommendations = recommend_matrix_factorization(user_id, num_recommendations=5)
    return jsonify(recommendations)

@app.route("/api/recommend/hybrid/<int:user_id>")
def api_recommend_hybrid(user_id):
    recommendations = recommend_hybrid(user_id, num_recommendations=10)
    return jsonify(recommendations)


if __name__ == "__main__":
    app.run(debug=True)
