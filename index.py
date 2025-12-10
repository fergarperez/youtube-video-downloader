import os
import re
from flask import Flask, request, jsonify
from yt_dlp import YoutubeDL, DownloadError
from concurrent.futures import ThreadPoolExecutor

# Initialize Flask application
# Fix 404 Error: By setting static_folder='.', Flask will look for index.html in the same directory.
app = Flask(__name__, static_folder='.') 
# Define the local folder where videos will be saved
DOWNLOAD_DIR = 'downloads'
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# Thread pool executor to handle downloads asynchronously
# This prevents the web server from hanging while waiting for a large download to complete
executor = ThreadPoolExecutor(max_workers=5)

# --- YT-DLP Configuration (Global Template) ---
# Options for downloading the video. We must copy this template in the function
# to prevent concurrent modification issues.
YDL_OPTS_TEMPLATE = {
    'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]', # Prioritize best quality MP4
    'outtmpl': os.path.join(DOWNLOAD_DIR, '%(title)s.%(ext)s'), # Save file to downloads folder
    'noplaylist': True, # Do not download playlists
    'quiet': True, # Suppress console output from yt-dlp
    'no_warnings': True, # Suppress warnings
    'retries': 5, # Retry download on failure
}

def download_video_task(url):
    """
    The actual task that runs yt-dlp to download the video.
    This runs in a separate thread.
    """
    # Create a local, thread-safe copy of the YDL options
    local_ydl_opts = YDL_OPTS_TEMPLATE.copy()
    
    try:
        # Use the local options copy for the initial YDL instance
        with YoutubeDL(local_ydl_opts) as ydl_info:
            # 1. Extract info to get the final filename before download (download=False)
            info = ydl_info.extract_info(url, download=False)
            
            # Fix: Check if info is a dictionary before accessing keys (solves "string indices must be integers" error)
            if not isinstance(info, dict):
                raise Exception("yt-dlp failed to extract video metadata. Info returned was not a dictionary.")
                
            # Clean the title for safe use as a filename
            title = info.get('title', 'video') 
            
            # yt-dlp handles most cleanup, but a simple scrub ensures safety
            safe_title = re.sub(r'[\\/:*?"<>|]', '', title).strip()
            
            # Update output template in the local copy with the calculated filename
            local_ydl_opts['outtmpl'] = os.path.join(DOWNLOAD_DIR, f'{safe_title}.mp4')

            # 2. Perform the actual download (must create a new YDL instance with the final options)
            with YoutubeDL(local_ydl_opts) as ydl_final:
                ydl_final.download([url])

            return f"Success! The video '{safe_title}.mp4' has been saved locally on the server in the folder: {DOWNLOAD_DIR}", 200
            
    except DownloadError as e:
        # Catch specific yt-dlp download errors (e.g., video unavailable)
        return f"Download Failed: The video URL is incorrect or the video is unavailable. Error: {e}", 500
    except Exception as e:
        # Catch other exceptions (network, permission, file-not-found, etc.)
        print(f"Internal Error in download_video_task for URL {url}: {e}")
        return f"An unexpected error occurred: {e}", 500

@app.route('/', methods=['GET'])
def index():
    """Serves the HTML form for the user."""
    # Flask can now find index.html in the root directory because static_folder='.' was set
    return app.send_static_file('index.html')

@app.route('/download', methods=['POST'])
def download():
    """Endpoint to trigger the asynchronous video download."""
    video_url = request.form.get('url')

    if not video_url:
        return jsonify({"message": "Error: Missing video URL in request."}), 400

    # Submit the heavy lifting to the thread pool executor
    future = executor.submit(download_video_task, video_url)
    
    # We must wait for the thread to complete to get the final result status code and message
    # This design is simplified for a single-user app. For production, you'd track the task ID.
    try:
        # Wait up to 10 minutes for download to finish
        result, status_code = future.result(timeout=600) 
        return jsonify({"message": result}), status_code
    except Exception as e:
        return jsonify({"message": f"Server Error while processing download thread: {e}"}), 500


if __name__ == '__main__':
    # Flask serves index.html from the current directory
    print(f"Server is running on http://127.0.0.1:5000")
    print(f"Open http://127.0.0.1:5000 in your browser to use the downloader.")
    # Run the server on the default Flask port (5000)
    app.run(port=5000)