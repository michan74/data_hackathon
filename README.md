# 渋谷区子育て公園ダッシュボード

このプロジェクトは、渋谷区の公園情報と天気データを組み合わせたWebダッシュボードです。

## 機能

- 渋谷区の公園情報の表示
- リアルタイムの天気情報
- 公衆無線LAN情報
- インタラクティブなマップ表示
- データの自動更新（5分間隔）

## 使用技術

- FastAPI（Webフレームワーク）
- Folium（地図表示）
- Plotly（グラフ表示）
- Docker（コンテナ化）

## セットアップ & 実行方法

### Dockerを使用する場合（推奨）

1. リポジトリをクローン
```bash
git clone <リポジトリURL>
cd data_hackathon
```

2. Dockerイメージをビルド
```bash
docker build -t dashboard-app .
```

3. コンテナを起動
```bash
docker run -p 8000:8000 dashboard-app
```

4. ブラウザで以下のURLにアクセス
```
http://localhost:8000
```

### ローカル環境で実行する場合

1. 依存関係をインストール
```bash
pip install -r requirements.txt
```

2. アプリケーションを起動
```bash
python dashboard10.py
```

## API エンドポイント

- `/` - メインダッシュボード
- `/api/parks` - 公園データAPI
- `/api/weather` - 天気データAPI

## ファイル構成

- `dashboard10.py` - メインアプリケーション
- `dockerfile` - Docker設定ファイル
- `requirements.txt` - Python依存関係
- `README.md` - このファイル

## 注意事項

- インターネット接続が必要です（外部APIからデータを取得するため）
- 初回起動時はデータの取得に少し時間がかかる場合があります
