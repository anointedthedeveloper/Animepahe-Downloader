# Troubleshooting Guide

## Issue: 403 Cloudflare Error on kwik.cx

### Symptoms
```
[ERROR] Size estimation failed: Expected 302 redirect from https://kwik.cx/d/..., got 403
[ERROR] EP01 link error: Expected 302 redirect from https://kwik.cx/d/..., got 403
```

### Root Cause
Cloudflare is blocking direct requests to kwik.cx. The app needs to solve the CF challenge first.

### Solutions (Try in Order)

**Solution 1: Use FlareSolverr (Recommended)**
1. Download FlareSolverr from: https://github.com/FlareSolverr/FlareSolverr/releases
2. Extract and place `flaresolverr.exe` in the `fs/` folder next to `app.py`
3. Restart the app — FlareSolverr will auto-launch
4. Go to **Downloads** tab → Click **🛡 Solve CF** button
5. Wait 60-90 seconds for CF to be solved
6. Try fetching episodes again

**Solution 2: Use Undetected-ChromeDriver**
1. Go to **Settings** ⚙
2. Select **Bypass Method** → **undetected-chromedriver**
3. Click **Solve CF** on Downloads page
4. Wait for Chrome to launch and solve CF
5. Try fetching episodes again

**Solution 3: Use Cloudscraper**
1. Go to **Settings** ⚙
2. Select **Bypass Method** → **cloudscraper**
3. Click **Solve CF** on Downloads page
4. Try fetching episodes again

**Solution 4: Manual Browser Bypass**
1. Go to **Settings** ⚙
2. Select **Bypass Method** → **Browser**
3. A browser window will open to solve CF manually
4. Complete the CF challenge
5. Try fetching episodes again

---

## Issue: Icon Not Showing

### Symptoms
- Logo appears as emoji (🎌) instead of custom icon
- Sidebar logo is missing

### Root Cause
PIL/Pillow library not installed or logo generation failed

### Solutions

**Solution 1: Install Pillow**
```bash
pip install Pillow
```
Then restart the app.

**Solution 2: Check Dependencies**
```bash
pip install -r requirements.txt
```

**Solution 3: Verify Installation**
```bash
python -c "from PIL import Image; print('PIL OK')"
```

---

## Issue: Images Not Loading (Posters, Thumbnails, Backgrounds)

### Symptoms
- Poster shows as 📺 emoji
- Episode thumbnails show as 🖼 emoji
- No banner background image
- Blank spaces where images should be

### Root Cause
1. PIL/Pillow not installed
2. Network issue accessing i.animepahe.pw
3. Cloudflare blocking image requests
4. Invalid image URLs

### Solutions

**Solution 1: Install Pillow**
```bash
pip install Pillow
```

**Solution 2: Solve Cloudflare**
1. Go to **Downloads** tab
2. Click **🛡 Solve CF** button
3. Wait for completion
4. Try fetching anime again

**Solution 3: Check Network**
1. Open browser and visit: https://i.animepahe.pw/
2. If it doesn't load, your ISP may be blocking it
3. Try using a VPN

**Solution 4: Check Logs**
1. Go to **Log** page
2. Look for errors containing "poster", "image", "403", "timeout"
3. Report specific errors

---

## Issue: Details Not Fetching (Genres, Synopsis, Studio)

### Symptoms
- Only title and episode count show
- No genres, synopsis, or studio information
- Details panel is empty

### Root Cause
1. Details fetch is running in background (takes 2-3 seconds)
2. Cloudflare blocking the details API
3. AnimePahe API not returning data for this anime

### Solutions

**Solution 1: Wait Longer**
- Details fetch happens in background
- Wait 3-5 seconds after fetching episodes
- Details should appear below the title

**Solution 2: Solve Cloudflare**
1. Go to **Downloads** tab
2. Click **🛡 Solve CF** button
3. Wait for completion
4. Try fetching anime again

**Solution 3: Check Logs**
1. Go to **Log** page
2. Look for "Full details" or "Details" messages
3. Check for any error messages

**Solution 4: Try Different Anime**
- Some anime may not have full details available
- Try a popular anime like "Attack on Titan" or "Demon Slayer"

---

## Issue: Background Images Not Showing

### Symptoms
- Anime header has no background image
- Only solid color background
- Banner area is empty

### Root Cause
1. Poster image not loading (see "Images Not Loading" section)
2. PIL/Pillow not installed
3. Image processing failed

### Solutions

**Solution 1: Install Pillow**
```bash
pip install Pillow
```

**Solution 2: Solve Cloudflare**
1. Go to **Downloads** tab
2. Click **🛡 Solve CF** button
3. Try fetching anime again

**Solution 3: Check Image URLs**
1. Go to **Log** page
2. Look for "Poster found" messages
3. Check if URLs are valid

---

## General Troubleshooting Steps

### Step 1: Check the Log Page
1. Go to **Log** tab
2. Look for any error messages
3. Search for keywords: "403", "error", "failed", "timeout"
4. Note the exact error message

### Step 2: Verify Dependencies
```bash
pip install -r requirements.txt
```

### Step 3: Check Cloudflare Status
1. Go to **Settings** ⚙
2. Check the bypass method indicator
3. If red/inactive, click **Solve CF** on Downloads page

### Step 4: Restart the App
1. Close the app completely
2. Wait 5 seconds
3. Restart the app
4. Try again

### Step 5: Check Network
1. Open browser and visit: https://animepahe.pw/
2. If it doesn't load, your network is blocked
3. Try using a VPN

### Step 6: Check curl
```bash
curl --version
```
If not found, install curl and add to PATH

---

## Advanced Debugging

### Enable Verbose Logging
1. Go to **Log** page
2. All messages are logged here
3. Look for [INFO], [ERROR], [SUCCESS] tags

### Check curl Installation
```bash
where curl.exe
```
Should show path to curl.exe

### Test Cloudflare Bypass
1. Go to **Settings** ⚙
2. Try each bypass method:
   - FlareSolverr (recommended)
   - undetected-chromedriver
   - cloudscraper
   - Browser

### Test Image Loading
1. Fetch an anime
2. Check if poster appears
3. Scroll through episodes
4. Check if thumbnails load

---

## Still Having Issues?

1. **Check the Log page** for specific error messages
2. **Try a different anime** to isolate the issue
3. **Restart the app** and try again
4. **Update dependencies**: `pip install -r requirements.txt --upgrade`
5. **Check GitHub issues** for similar problems
6. **Report the issue** with:
   - Exact error message from Log page
   - Anime URL you're trying to download
   - Your bypass method
   - Your OS and Python version

---

## Quick Reference

| Issue | Quick Fix |
|-------|-----------|
| 403 Error | Click "Solve CF" on Downloads page |
| No Icon | `pip install Pillow` |
| No Images | Solve CF + Install Pillow |
| No Details | Wait 3-5 seconds, then check Log |
| No Background | Install Pillow + Solve CF |
| Slow Downloads | Reduce concurrent downloads in Settings |
| Timeout Errors | Increase timeout in Settings |

