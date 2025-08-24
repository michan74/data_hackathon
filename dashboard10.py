#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🌤️ Vercel対応 天気連動公園ダッシュボード
FastAPIベース・自動更新機能付き
"""

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
import asyncio
import aiohttp
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
import folium
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import json
from pathlib import Path
import os
from typing import Dict, List, Any
import warnings
warnings.filterwarnings('ignore')

# FastAPIアプリケーション
app = FastAPI(title="渋谷区子育て公園ダッシュボード")

# CORS設定
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# グローバル変数でキャッシュ管理
cache = {
    "parks_data": None,
    "weather_data": None,
    "last_update": None,
    "update_lock": asyncio.Lock()
}

# データソース
PARKS_ITEM = "992a844b724d43f3a5fd39b30bce5d5c"
CRIME_ITEM = "467ce7dbe26a4ada99a51987ca9d6d9b"
TOILETS_ITEM = "648215e717374187a1c6d9ce3a7d7a10"
WIFI_ITEM = "296fb2b133554763a31c4bf071ecb958"

class DataFetcher:
    """非同期データ取得クラス"""
    
    @staticmethod
    async def fetch_weather():
        """気象庁APIから天気データを非同期取得"""
        async with aiohttp.ClientSession() as session:
            try:
                overview_url = "https://www.jma.go.jp/bosai/forecast/data/overview_forecast/130000.json"
                forecast_url = "https://www.jma.go.jp/bosai/forecast/data/forecast/130000.json"
                
                async with session.get(overview_url, timeout=5) as resp:
                    overview_data = await resp.json()
                
                async with session.get(forecast_url, timeout=5) as resp:
                    forecast_data = await resp.json()
                
                weather_info = {
                    'text': overview_data.get('text', '天気情報取得中'),
                    'area': '東京地方',
                    'weather': ['晴れ'],
                    'publishingOffice': overview_data.get('publishingOffice', '気象庁'),
                    'reportDatetime': datetime.now().isoformat()
                }
                
                if forecast_data and len(forecast_data) > 0:
                    today = forecast_data[0]['timeSeries'][0]['areas'][0]
                    weather_info['weather'] = today.get('weathers', today.get('weather', ['晴れ']))
                    weather_info['area'] = today.get('area', {}).get('name', '東京地方')
                
                return weather_info
                
            except Exception as e:
                print(f"天気データ取得エラー: {e}")
                return {
                    'text': '晴れ時々曇り',
                    'area': '東京地方',
                    'weather': ['晴れ時々曇り'],
                    'publishingOffice': '気象庁',
                    'reportDatetime': datetime.now().isoformat()
                }
    
    @staticmethod
    async def fetch_arcgis_data(item_id: str) -> pd.DataFrame:
        """ArcGISデータを非同期取得"""
        async with aiohttp.ClientSession() as session:
            try:
                meta_url = f"https://www.arcgis.com/sharing/rest/content/items/{item_id}?f=pjson"
                async with session.get(meta_url) as resp:
                    # content_typeに関わらずJSONとして読み込む
                    text = await resp.text()
                    import json
                    meta = json.loads(text)
                
                svc_url = meta.get("url")
                if not svc_url:
                    return pd.DataFrame()
                
                # データ取得
                query_url = f"{svc_url}/0/query"
                params = {
                    "where": "1=1",
                    "outFields": "*",
                    "f": "json",
                    "resultRecordCount": 2000,
                    "outSR": 4326
                }
                
                async with session.get(query_url, params=params) as resp:
                    text = await resp.text()
                    data = json.loads(text)
                
                rows = []
                for feat in data.get("features", []):
                    rec = feat["attributes"]
                    geom = feat.get("geometry", {})
                    if "y" in geom and "x" in geom:
                        rec["_lat"] = geom["y"]
                        rec["_lon"] = geom["x"]
                    rows.append(rec)
                
                return pd.DataFrame(rows)
                
            except Exception as e:
                print(f"ArcGISデータ取得エラー ({item_id}): {e}")
                return pd.DataFrame()

async def update_data():
    """データを更新（5分ごとに実行）"""
    async with cache["update_lock"]:
        print(f"データ更新開始: {datetime.now()}")
        
        # 天気データ取得
        weather_data = await DataFetcher.fetch_weather()
        
        # 各種オープンデータ取得
        parks_task = DataFetcher.fetch_arcgis_data(PARKS_ITEM)
        crimes_task = DataFetcher.fetch_arcgis_data(CRIME_ITEM)
        toilets_task = DataFetcher.fetch_arcgis_data(TOILETS_ITEM)
        wifi_task = DataFetcher.fetch_arcgis_data(WIFI_ITEM)
        
        parks, crimes, toilets, wifi = await asyncio.gather(
            parks_task, crimes_task, toilets_task, wifi_task
        )
        
        if parks.empty:
            print("公園データが空です - サンプルデータを使用")
            # サンプルデータで動作確認
            parks = pd.DataFrame({
                '名称': ['代々木公園', '渋谷区役所前公園', '恵比寿公園', '神宮前公園', '千駄ヶ谷公園'],
                '所在地': ['渋谷区代々木神園町', '渋谷区宇田川町', '渋谷区恵比寿西', '渋谷区神宮前', '渋谷区千駄ヶ谷'],
                'lat': [35.6714, 35.6638, 35.6462, 35.6684, 35.6813],
                'lon': [139.6949, 139.6989, 139.7105, 139.7035, 139.7118],
                '_lat': [35.6714, 35.6638, 35.6462, 35.6684, 35.6813],
                '_lon': [139.6949, 139.6989, 139.7105, 139.7035, 139.7118]
            })
            
            # サンプル犯罪データ
            crimes = pd.DataFrame({
                '町丁目': ['代々木', '宇田川町', '恵比寿西', '神宮前', '千駄ヶ谷'],
                '刑法犯数': [10, 15, 8, 12, 5]
            })
            
            # サンプルトイレデータ
            toilets = pd.DataFrame({
                '名称': ['トイレ1', 'トイレ2', 'トイレ3'],
                '_lat': [35.6714, 35.6638, 35.6462],
                '_lon': [139.6949, 139.6989, 139.7105]
            })
            
            # サンプルWiFiデータ
            wifi = pd.DataFrame({
                '名称': ['WiFi1', 'WiFi2'],
                '_lat': [35.6684, 35.6813],
                '_lon': [139.7035, 139.7118]
            })
        
        # データ処理
        processed_data = process_park_data(parks, crimes, toilets, wifi, weather_data)
        
        # キャッシュ更新
        cache["parks_data"] = processed_data
        cache["weather_data"] = weather_data
        cache["last_update"] = datetime.now()
        
        print(f"データ更新完了: {datetime.now()}")
        return True

def process_park_data(parks, crimes, toilets, wifi, weather_data):
    """公園データを処理"""
    # カラム名の統一
    parks = parks.rename(columns={
        "名称": "名称",
        "所在地_町字": "所在地",
        "緯度": "lat",
        "経度": "lon"
    })
    
    # 緯度経度の補完
    parks["lat"] = parks["lat"].fillna(parks.get("_lat", 0))
    parks["lon"] = parks["lon"].fillna(parks.get("_lon", 0))
    
    # 町丁目推定と犯罪データマージ
    if not crimes.empty:
        towns = crimes["町丁目"].dropna().unique().astype(str).tolist()
        
        def extract_town(addr):
            if not isinstance(addr, str):
                return None
            hits = [t for t in towns if t in addr]
            return max(hits, key=len) if hits else None
        
        parks["町丁目推定"] = parks["所在地"].apply(extract_town)
        
        crime_sum = crimes.groupby("町丁目")["刑法犯数"].sum().reset_index()
        crime_sum.columns = ["町丁目", "crime_total"]
        
        parks = parks.merge(crime_sum, left_on="町丁目推定", right_on="町丁目", how="left")
        parks["crime_total"] = parks["crime_total"].fillna(parks["crime_total"].median() if not parks["crime_total"].isna().all() else 0)
    else:
        parks["crime_total"] = 0
        parks["町丁目推定"] = "不明"
    
    # 安心度スコア計算
    if parks["crime_total"].max() > parks["crime_total"].min():
        parks["crime_norm_inv"] = (parks["crime_total"].max() - parks["crime_total"]) / (parks["crime_total"].max() - parks["crime_total"].min())
    else:
        parks["crime_norm_inv"] = 0.5
    
    parks["安心度スコア"] = (parks["crime_norm_inv"] * 100).round(1)
    
    # トイレ・WiFiカウント
    def count_nearby(df_target, points, radius=0.002):
        if points.empty:
            return [0] * len(df_target)
        
        points["lat"] = points.get("緯度", points.get("_lat", 0))
        points["lon"] = points.get("経度", points.get("_lon", 0))
        
        counts = []
        for _, r in df_target.iterrows():
            lat, lon = r["lat"], r["lon"]
            if pd.isna(lat) or pd.isna(lon):
                counts.append(0)
                continue
            cnt = ((abs(points["lat"]-lat) <= radius) & (abs(points["lon"]-lon) <= radius)).sum()
            counts.append(int(cnt))
        return counts
    
    parks["toilet_count"] = count_nearby(parks, toilets)
    parks["wifi_count"] = count_nearby(parks, wifi)
    
    # 快適度スコア
    for col in ["安心度スコア", "toilet_count", "wifi_count"]:
        col_max = parks[col].max()
        col_min = parks[col].min()
        if col_max > col_min:
            parks[col+"_norm"] = (parks[col] - col_min) / (col_max - col_min)
        else:
            parks[col+"_norm"] = 0.5
    
    parks["快適度スコア"] = (parks["安心度スコア_norm"] + parks["toilet_count_norm"] + parks["wifi_count_norm"]) / 3 * 100
    
    # 天気調整スコア
    current_weather = weather_data['weather'][0] if weather_data.get('weather') else '晴れ'
    weather_multiplier = 1.0
    
    if '雨' in current_weather:
        weather_multiplier = 0.8
    elif '晴れ' in current_weather:
        weather_multiplier = 1.2
    
    parks["天気調整スコア"] = (parks["快適度スコア"] * weather_multiplier).clip(upper=100)
    
    return parks

def create_bright_map(parks_data, weather_data):
    """明るい配色のマップを作成"""
    # weather_dataがNoneの場合の処理
    if weather_data is None:
        weather_data = {'weather': ['晴れ']}
    
    current_weather = weather_data.get('weather', ['晴れ'])[0] if weather_data.get('weather') else '晴れ'
    
    # 明るい地図スタイル
    m = folium.Map(
        location=[35.66, 139.7],
        zoom_start=13,
        tiles='OpenStreetMap',  # 明るい標準マップ
        control_scale=True
    )
    
    # カスタムタイルレイヤー追加（より明るいスタイル）
    folium.TileLayer(
        tiles='https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
        attr='© OpenStreetMap contributors © CARTO',
        name='明るいマップ',
        overlay=False,
        control=True
    ).add_to(m)
    
    # 公園マーカー
    for _, park in parks_data.iterrows():
        score = park['天気調整スコア']
        
        # スコアに応じた明るい色分け
        if score >= 80:
            color = '#00C851'  # 明るい緑
            icon_color = 'white'
            icon = 'star'
        elif score >= 60:
            color = '#FFD700'  # ゴールド
            icon_color = 'white'
            icon = 'thumbs-up'
        elif score >= 40:
            color = '#FF8C00'  # オレンジ
            icon_color = 'white'
            icon = 'info-sign'
        else:
            color = '#FF4444'  # 明るい赤
            icon_color = 'white'
            icon = 'warning-sign'
        
        # ポップアップHTML
        popup_html = f"""
        <div style="min-width: 280px; font-family: 'Hiragino Sans', Arial, sans-serif;">
            <h3 style="color: #2c3e50; margin: 0 0 10px 0;">
                {park['名称']}
            </h3>
            
            <div style="background: linear-gradient(135deg, #667eea, #764ba2); 
                        color: white; padding: 15px; border-radius: 8px; margin-bottom: 10px;">
                <div style="font-size: 24px; font-weight: bold; text-align: center;">
                    総合スコア: {score:.1f}点
                </div>
                <div style="font-size: 12px; text-align: center; margin-top: 5px;">
                    天気: {current_weather}
                </div>
            </div>
            
            <table style="width: 100%; border-collapse: collapse;">
                <tr>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1;">
                        <strong>🛡️ 安心度</strong>
                    </td>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1; text-align: right;">
                        {park['安心度スコア']:.1f}点
                    </td>
                </tr>
                <tr>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1;">
                        <strong>😊 快適度</strong>
                    </td>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1; text-align: right;">
                        {park['快適度スコア']:.1f}点
                    </td>
                </tr>
                <tr>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1;">
                        <strong>🚻 トイレ</strong>
                    </td>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1; text-align: right;">
                        {park['toilet_count']}箇所
                    </td>
                </tr>
                <tr>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1;">
                        <strong>📶 WiFi</strong>
                    </td>
                    <td style="padding: 8px; border-bottom: 1px solid #ecf0f1; text-align: right;">
                        {park['wifi_count']}箇所
                    </td>
                </tr>
                <tr>
                    <td style="padding: 8px;">
                        <strong>🚨 犯罪件数</strong>
                    </td>
                    <td style="padding: 8px; text-align: right;">
                        {park.get('crime_total', 0):.0f}件
                    </td>
                </tr>
            </table>
        </div>
        """
        
        # マーカー追加
        folium.Marker(
            location=[park["lat"], park["lon"]],
            popup=folium.Popup(popup_html, max_width=300),
            tooltip=f"{park['名称']} - スコア: {score:.1f}点",
            icon=folium.Icon(
                color='white',
                icon_color=color,
                icon=icon,
                prefix='glyphicon'
            )
        ).add_to(m)
    
    # レイヤーコントロール
    folium.LayerControl().add_to(m)
    
    return m._repr_html_()

def create_detail_charts(parks_data):
    """詳細分析チャート作成"""
    charts = {}
    
    # 1. トイレ数ランキング
    fig_toilet = go.Figure()
    top_toilets = parks_data.nlargest(10, 'toilet_count')[['名称', 'toilet_count']].sort_values('toilet_count')
    
    fig_toilet.add_trace(go.Bar(
        x=top_toilets['toilet_count'],
        y=top_toilets['名称'],
        orientation='h',
        marker=dict(
            color=top_toilets['toilet_count'],
            colorscale='Blues',
            showscale=True,
            colorbar=dict(title="トイレ数")
        ),
        text=top_toilets['toilet_count'],
        textposition='outside'
    ))
    
    fig_toilet.update_layout(
        title="トイレ設備 TOP10",
        xaxis_title="トイレ数",
        yaxis_title="",
        height=400,
        margin=dict(l=150),
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['toilet'] = fig_toilet
    
    # 2. WiFi設備ランキング
    fig_wifi = go.Figure()
    top_wifi = parks_data.nlargest(10, 'wifi_count')[['名称', 'wifi_count']].sort_values('wifi_count')
    
    fig_wifi.add_trace(go.Bar(
        x=top_wifi['wifi_count'],
        y=top_wifi['名称'],
        orientation='h',
        marker=dict(
            color=top_wifi['wifi_count'],
            colorscale='Greens',
            showscale=True,
            colorbar=dict(title="WiFi数")
        ),
        text=top_wifi['wifi_count'],
        textposition='outside'
    ))
    
    fig_wifi.update_layout(
        title="WiFi設備 TOP10",
        xaxis_title="WiFi数",
        yaxis_title="",
        height=400,
        margin=dict(l=150),
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['wifi'] = fig_wifi
    
    # 3. 犯罪件数（少ない順）
    fig_crime = go.Figure()
    safest_parks = parks_data.nsmallest(10, 'crime_total')[['名称', 'crime_total']].sort_values('crime_total', ascending=False)
    
    fig_crime.add_trace(go.Bar(
        x=safest_parks['crime_total'],
        y=safest_parks['名称'],
        orientation='h',
        marker=dict(
            color=safest_parks['crime_total'],
            colorscale='RdYlGn_r',
            showscale=True,
            colorbar=dict(title="犯罪件数")
        ),
        text=safest_parks['crime_total'].round(),
        textposition='outside'
    ))
    
    fig_crime.update_layout(
        title="安全な地域 TOP10（犯罪件数が少ない）",
        xaxis_title="犯罪件数",
        yaxis_title="",
        height=400,
        margin=dict(l=150),
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['crime'] = fig_crime
    
    # 4. 総合スコアランキング
    fig_total = go.Figure()
    top_parks = parks_data.nlargest(10, '天気調整スコア')[['名称', '天気調整スコア']].sort_values('天気調整スコア')
    
    fig_total.add_trace(go.Bar(
        x=top_parks['天気調整スコア'],
        y=top_parks['名称'],
        orientation='h',
        marker=dict(
            color=top_parks['天気調整スコア'],
            colorscale='Viridis',
            showscale=True,
            colorbar=dict(title="スコア")
        ),
        text=top_parks['天気調整スコア'].round(1),
        textposition='outside'
    ))
    
    fig_total.update_layout(
        title="総合評価 TOP10",
        xaxis_title="スコア",
        yaxis_title="",
        height=400,
        margin=dict(l=150),
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['total'] = fig_total
    
    # 5. 設備相関バブルチャート
    fig_bubble = px.scatter(
        parks_data,
        x='toilet_count',
        y='wifi_count',
        size='天気調整スコア',
        color='安心度スコア',
        hover_name='名称',
        hover_data={'快適度スコア': ':.1f', '天気調整スコア': ':.1f'},
        title="設備と評価の相関",
        labels={
            'toilet_count': 'トイレ数',
            'wifi_count': 'WiFi数',
            '安心度スコア': '安心度'
        },
        color_continuous_scale='RdYlGn',
        size_max=30
    )
    
    fig_bubble.update_layout(
        height=500,
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['bubble'] = fig_bubble
    
    # 6. スコア分布
    fig_dist = make_subplots(
        rows=2, cols=2,
        subplot_titles=('安心度スコア分布', '快適度スコア分布', 
                       '天気調整スコア分布', '犯罪件数分布')
    )
    
    fig_dist.add_trace(
        go.Histogram(x=parks_data['安心度スコア'], nbinsx=20, 
                    marker_color='#3498db', name='安心度'),
        row=1, col=1
    )
    
    fig_dist.add_trace(
        go.Histogram(x=parks_data['快適度スコア'], nbinsx=20,
                    marker_color='#2ecc71', name='快適度'),
        row=1, col=2
    )
    
    fig_dist.add_trace(
        go.Histogram(x=parks_data['天気調整スコア'], nbinsx=20,
                    marker_color='#e74c3c', name='天気調整'),
        row=2, col=1
    )
    
    fig_dist.add_trace(
        go.Histogram(x=parks_data['crime_total'], nbinsx=20,
                    marker_color='#f39c12', name='犯罪件数'),
        row=2, col=2
    )
    
    fig_dist.update_layout(
        title_text="各指標の分布",
        showlegend=False,
        height=600,
        plot_bgcolor='white',
        paper_bgcolor='white'
    )
    
    charts['distribution'] = fig_dist
    
    return charts

@app.get("/", response_class=HTMLResponse)
async def home():
    """メインページ"""
    if cache["parks_data"] is None:
        await update_data()
    
    # データが取得できなかった場合のエラーページ
    if cache["parks_data"] is None or cache["parks_data"].empty:
        return HTMLResponse("""
        <!DOCTYPE html>
        <html lang="ja">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>エラー - 渋谷区 子育て公園ダッシュボード</title>
            <style>
                body {
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Hiragino Sans', Arial, sans-serif;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    margin: 0;
                }
                .error-container {
                    background: white;
                    padding: 40px;
                    border-radius: 10px;
                    box-shadow: 0 2px 20px rgba(0,0,0,0.1);
                    text-align: center;
                    max-width: 500px;
                }
                h1 {
                    color: #e74c3c;
                    margin-bottom: 20px;
                }
                p {
                    color: #7f8c8d;
                    line-height: 1.6;
                }
                .retry-button {
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 12px 30px;
                    border-radius: 5px;
                    font-size: 16px;
                    cursor: pointer;
                    margin-top: 20px;
                }
                .retry-button:hover {
                    background: #5a67d8;
                }
            </style>
        </head>
        <body>
            <div class="error-container">
                <h1>⚠️ データ取得エラー</h1>
                <p>公園データの取得に失敗しました。<br>しばらくしてから再度お試しください。</p>
                <p style="font-size: 14px; margin-top: 20px;">
                    エラー内容：ArcGISサーバーへの接続に問題が発生しています。
                </p>
                <button class="retry-button" onclick="location.reload()">再試行</button>
            </div>
            <script>
                // 30秒後に自動リトライ
                setTimeout(() => {
                    location.reload();
                }, 30000);
            </script>
        </body>
        </html>
        """)
    
    parks_data = cache["parks_data"]
    weather_data = cache["weather_data"]
    last_update = cache["last_update"]
    
    # マップとチャート生成
    map_html = create_bright_map(parks_data, weather_data)
    charts = create_detail_charts(parks_data)
    
    # 統計情報
    stats = {
        'total_parks': len(parks_data),
        'avg_safety': parks_data['安心度スコア'].mean(),
        'avg_comfort': parks_data['快適度スコア'].mean(),
        'max_score': parks_data['天気調整スコア'].max(),
        'total_toilets': parks_data['toilet_count'].sum(),
        'total_wifi': parks_data['wifi_count'].sum()
    }
    
    # おすすめ公園
    top_parks = parks_data.nlargest(3, '天気調整スコア')
    
    # HTML生成
    html = f"""
    <!DOCTYPE html>
    <html lang="ja">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>渋谷区 子育て公園ダッシュボード</title>
        <script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
        <style>
            * {{
                margin: 0;
                padding: 0;
                box-sizing: border-box;
            }}
            
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Hiragino Sans', Arial, sans-serif;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
            }}
            
            .header {{
                background: white;
                padding: 20px 0;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            }}
            
            .container {{
                max-width: 1400px;
                margin: 0 auto;
                padding: 0 20px;
            }}
            
            h1 {{
                color: #2c3e50;
                font-size: 2.5em;
                text-align: center;
            }}
            
            .subtitle {{
                text-align: center;
                color: #7f8c8d;
                margin-top: 10px;
            }}
            
            .update-info {{
                text-align: center;
                margin: 20px 0;
                padding: 15px;
                background: #e8f5e9;
                border-radius: 8px;
                color: #2e7d32;
            }}
            
            .update-timer {{
                display: inline-block;
                margin-left: 10px;
                font-weight: bold;
            }}
            
            .stats-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                gap: 20px;
                margin: 30px 0;
            }}
            
            .stat-card {{
                background: white;
                padding: 20px;
                border-radius: 10px;
                text-align: center;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            }}
            
            .stat-value {{
                font-size: 2em;
                font-weight: bold;
                color: #667eea;
            }}
            
            .stat-label {{
                color: #7f8c8d;
                margin-top: 5px;
            }}
            
            .weather-card {{
                background: white;
                padding: 25px;
                border-radius: 10px;
                margin: 20px 0;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            }}
            
            .weather-content {{
                display: flex;
                justify-content: space-around;
                align-items: center;
                flex-wrap: wrap;
            }}
            
            .top-parks {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
                gap: 20px;
                margin: 30px 0;
            }}
            
            .park-card {{
                background: white;
                padding: 20px;
                border-radius: 10px;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
                transition: transform 0.3s;
            }}
            
            .park-card:hover {{
                transform: translateY(-5px);
            }}
            
            .park-rank {{
                display: inline-block;
                background: linear-gradient(135deg, #667eea, #764ba2);
                color: white;
                padding: 5px 15px;
                border-radius: 20px;
                font-weight: bold;
            }}
            
            .park-score {{
                font-size: 1.8em;
                color: #e74c3c;
                font-weight: bold;
                margin: 10px 0;
            }}
            
            .map-container {{
                background: white;
                border-radius: 10px;
                padding: 20px;
                margin: 30px 0;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
                height: 600px;
            }}
            
            .charts-section {{
                background: white;
                border-radius: 10px;
                padding: 20px;
                margin: 30px 0;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            }}
            
            .chart-container {{
                margin: 20px 0;
            }}
            
            .tabs {{
                display: flex;
                border-bottom: 2px solid #ecf0f1;
                margin-bottom: 20px;
            }}
            
            .tab {{
                padding: 10px 20px;
                cursor: pointer;
                background: none;
                border: none;
                font-size: 1em;
                color: #7f8c8d;
                transition: all 0.3s;
            }}
            
            .tab:hover {{
                color: #667eea;
            }}
            
            .tab.active {{
                color: #667eea;
                border-bottom: 3px solid #667eea;
            }}
            
            .tab-content {{
                display: none;
            }}
            
            .tab-content.active {{
                display: block;
            }}
            
            @media (max-width: 768px) {{
                .stats-grid {{
                    grid-template-columns: 1fr;
                }}
                
                h1 {{
                    font-size: 1.8em;
                }}
            }}
        </style>
    </head>
    <body>
        <div class="header">
            <div class="container">
                <h1>🌤️ 渋谷区 子育て公園ダッシュボード</h1>
                <p class="subtitle">リアルタイム天気連動・安全性評価システム</p>
            </div>
        </div>
        
        <div class="container">
            <div class="update-info">
                <span>🔄 最終更新: {last_update.strftime('%Y年%m月%d日 %H:%M:%S')}</span>
                <span class="update-timer" id="updateTimer"></span>
                <div style="margin-top: 10px;">
                    <small>データは5分ごとに自動更新されます</small>
                </div>
            </div>
            
            <!-- 統計情報 -->
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value">{stats['total_parks']}</div>
                    <div class="stat-label">分析公園数</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats['avg_safety']:.1f}</div>
                    <div class="stat-label">平均安心度</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats['avg_comfort']:.1f}</div>
                    <div class="stat-label">平均快適度</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats['max_score']:.1f}</div>
                    <div class="stat-label">最高評価</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats['total_toilets']}</div>
                    <div class="stat-label">総トイレ数</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{stats['total_wifi']}</div>
                    <div class="stat-label">総WiFi数</div>
                </div>
            </div>
            
            <!-- 天気情報 -->
            <div class="weather-card">
                <h2>🌤️ 現在の天気</h2>
                <div class="weather-content">
                    <div>
                        <strong>地域:</strong> {weather_data['area']}
                    </div>
                    <div>
                        <strong>天気:</strong> {weather_data['weather'][0] if weather_data.get('weather') else '晴れ'}
                    </div>
                    <div>
                        <strong>発表:</strong> {weather_data['publishingOffice']}
                    </div>
                </div>
            </div>
            
            <!-- おすすめ公園 -->
            <h2 style="color: white; margin: 30px 0 20px;">🏆 本日のおすすめ公園 TOP3</h2>
            <div class="top-parks">
    """
    
    for i, (_, park) in enumerate(top_parks.iterrows(), 1):
        html += f"""
                <div class="park-card">
                    <span class="park-rank">#{i}</span>
                    <h3>{park['名称']}</h3>
                    <div class="park-score">{park['天気調整スコア']:.1f}点</div>
                    <div>安心度: {park['安心度スコア']:.1f}点</div>
                    <div>トイレ: {park['toilet_count']}箇所 | WiFi: {park['wifi_count']}箇所</div>
                </div>
        """
    
    html += f"""
            </div>
            
            <!-- マップ -->
            <div class="map-container">
                <h2>🗺️ 公園マップ</h2>
                {map_html}
            </div>
            
            <!-- 詳細グラフ -->
            <div class="charts-section">
                <h2>📊 詳細分析</h2>
                <div class="tabs">
                    <button class="tab active" onclick="showTab('total')">総合評価</button>
                    <button class="tab" onclick="showTab('toilet')">トイレ設備</button>
                    <button class="tab" onclick="showTab('wifi')">WiFi設備</button>
                    <button class="tab" onclick="showTab('crime')">安全性</button>
                    <button class="tab" onclick="showTab('bubble')">相関分析</button>
                    <button class="tab" onclick="showTab('distribution')">分布</button>
                </div>
    """
    
    for name, fig in charts.items():
        active = 'active' if name == 'total' else ''
        html += f"""
                <div id="{name}" class="tab-content {active}">
                    {fig.to_html(include_plotlyjs=False, div_id=f"chart_{name}")}
                </div>
        """
    
    html += """
            </div>
        </div>
        
        <script>
            // タブ切り替え
            function showTab(tabName) {
                const contents = document.querySelectorAll('.tab-content');
                contents.forEach(content => {
                    content.classList.remove('active');
                });
                
                const tabs = document.querySelectorAll('.tab');
                tabs.forEach(tab => {
                    tab.classList.remove('active');
                });
                
                document.getElementById(tabName).classList.add('active');
                event.target.classList.add('active');
                
                window.dispatchEvent(new Event('resize'));
            }
            
            // 自動更新タイマー
            let lastUpdate = new Date();
            setInterval(() => {
                const now = new Date();
                const diff = Math.floor((now - lastUpdate) / 1000);
                const minutes = Math.floor(diff / 60);
                const seconds = diff % 60;
                const remaining = 300 - diff; // 5分 = 300秒
                
                if (remaining > 0) {
                    const remMin = Math.floor(remaining / 60);
                    const remSec = remaining % 60;
                    document.getElementById('updateTimer').textContent = 
                        `次回更新まで: ${remMin}分${remSec}秒`;
                } else {
                    location.reload();
                }
            }, 1000);
            
            // 5分ごとに自動リロード
            setTimeout(() => {
                location.reload();
            }, 300000);
        </script>
    </body>
    </html>
    """
    
    return html

@app.get("/api/data")
async def get_data():
    """APIエンドポイント - JSON形式でデータ取得"""
    if cache["parks_data"] is None:
        await update_data()
    
    return JSONResponse({
        "parks": cache["parks_data"].to_dict(orient="records"),
        "weather": cache["weather_data"],
        "last_update": cache["last_update"].isoformat() if cache["last_update"] else None
    })

@app.on_event("startup")
async def startup_event():
    """起動時の処理"""
    # 初回データ取得
    await update_data()
    
    # 5分ごとの定期更新タスク
    async def periodic_update():
        while True:
            await asyncio.sleep(300)  # 5分待機
            await update_data()
    
    asyncio.create_task(periodic_update())

# Vercel用のハンドラー
app = app

if __name__ == "__main__":
    # ローカル実行用
    uvicorn.run(app, host="0.0.0.0", port=8000)