import os, io, zipfile, tempfile, subprocess, secrets, shutil
from pathlib import Path, PurePosixPath
from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.responses import Response, JSONResponse

app = FastAPI(title="Universal APK Maker Build Server", version="0.7.0")
API_KEY = os.environ.get("BUILDER_API_KEY", "")
MAX_UPLOAD = 30 * 1024 * 1024
MAX_FILES = 150
MAX_TOTAL = 40 * 1024 * 1024

@app.get("/health")
def health():
    return {"status": "ok", "builder": "html-webview", "version": "0.7.0"}

def safe_extract(data: bytes, dest: Path):
    total = 0; files = 0; names = set()
    try: zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile: raise HTTPException(400, "Uploaded file is not a valid ZIP")
    with zf:
        for info in zf.infolist():
            name = info.filename.replace('\\', '/')
            path = PurePosixPath(name)
            if any(ord(ch) < 32 for ch in name) or chr(34) in name or path.is_absolute() or any(x in ('..', '.') for x in path.parts) or ':' in name:
                raise HTTPException(400, f"Unsafe ZIP path: {name[:100]}")
            if info.is_dir(): continue
            files += 1
            if files > MAX_FILES: raise HTTPException(413, "ZIP contains too many files (limit 150)")
            key = name.casefold()
            if key in names: raise HTTPException(400, "Duplicate ZIP file path")
            names.add(key)
            total += info.file_size
            if total > MAX_TOTAL: raise HTTPException(413, "Expanded project exceeds 40 MB")
            if info.file_size > 8 * 1024 * 1024: raise HTTPException(413, "A project file exceeds 8 MB")
            target = (dest / Path(*path.parts)).resolve()
            if dest.resolve() not in target.parents: raise HTTPException(400, "Unsafe ZIP path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open('wb') as out: shutil.copyfileobj(src, out)
    htmls = list(dest.rglob('index.html')) or list(dest.rglob('*.html'))
    if not htmls: raise HTTPException(400, "No index.html or .html file found. Upload a static HTML/CSS/JS website ZIP.")
    # Strip exactly one wrapper directory when the website sits under one folder.
    html = htmls[0]
    if html.parent == dest and len(list(dest.iterdir())) == 1 and next(dest.iterdir()).is_dir():
        wrapper = next(dest.iterdir())
        for item in list(wrapper.iterdir()): shutil.move(str(item), str(dest/item.name))
        wrapper.rmdir()
    return htmls[0].relative_to(dest).as_posix()

def write_android_project(root: Path, start_page: str):
    app = root/'app'; (app/'src/main/assets').mkdir(parents=True)
    # copy imported website to assets; HTML start path remains relative
    (app/'src/main/assets').joinpath('site').mkdir()
    for item in list((root/'site_input').rglob('*')):
        if item.is_file():
            rel=item.relative_to(root/'site_input'); target=app/'src/main/assets/site'/rel
            target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(item,target)
    (root/'settings.gradle.kts').write_text('''pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }\ndependencyResolutionManagement { repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS); repositories { google(); mavenCentral() } }\nrootProject.name = "GeneratedWebApp"\ninclude(":app")\n''')
    (root/'build.gradle.kts').write_text('''plugins { id("com.android.application") version "8.7.3" apply false }\n''')
    (root/'gradle.properties').write_text('org.gradle.jvmargs=-Xmx2g -Dfile.encoding=UTF-8\nandroid.useAndroidX=true\n')
    (app/'build.gradle.kts').write_text('''plugins { id("com.android.application") }\nandroid { namespace = "com.generated.webapp"; compileSdk = 35; defaultConfig { applicationId = "com.generated.webapp"; minSdk = 23; targetSdk = 28; versionCode = 1; versionName = "1.0" } }\n''')
    manifest=app/'src/main/AndroidManifest.xml'; manifest.parent.mkdir(parents=True,exist_ok=True)
    manifest.write_text('''<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application android:theme="@android:style/Theme.Material.Light.NoActionBar" android:label="My Web App" android:usesCleartextTraffic="false"><activity android:name=".MainActivity" android:exported="true"><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>''')
    java=app/'src/main/java/com/generated/webapp/MainActivity.java'; java.parent.mkdir(parents=True,exist_ok=True)
    java.write_text(f'''package com.generated.webapp;\nimport android.app.Activity; import android.os.Bundle; import android.webkit.WebView; import android.webkit.WebViewClient;\npublic class MainActivity extends Activity {{ @Override public void onCreate(Bundle b) {{ super.onCreate(b); WebView w=new WebView(this); w.getSettings().setJavaScriptEnabled(true); w.setWebViewClient(new WebViewClient()); setContentView(w); w.loadUrl("file:///android_asset/site/{start_page}"); }} }}''')

@app.post('/build')
async def build(project: UploadFile = File(...), x_api_key: str = Header(default="")):
    if not API_KEY or len(API_KEY) < 24: raise HTTPException(503, "Server administrator has not configured a strong BUILDER_API_KEY")
    if not secrets.compare_digest(x_api_key, API_KEY): raise HTTPException(401, "Invalid API key")
    if not project.filename.lower().endswith('.zip'): raise HTTPException(400, "Upload a .zip website project")
    data = await project.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD: raise HTTPException(413, "Upload exceeds 30 MB")
    with tempfile.TemporaryDirectory(prefix='uapm-') as tmp:
        root=Path(tmp); source=root/'site_input'; source.mkdir()
        start=safe_extract(data, source)
        # If one wrapper folder exists, move its contents to root.
        children=list(source.iterdir())
        if len(children)==1 and children[0].is_dir():
            wrapper=children[0]
            for x in list(wrapper.iterdir()): shutil.move(str(x),str(source/x.name))
            wrapper.rmdir()
        # Re-resolve start page after wrapper normalization.
        candidates=list(source.rglob('index.html')) or list(source.rglob('*.html'))
        if not candidates: raise HTTPException(400,"No HTML entry file found")
        start=candidates[0].relative_to(source).as_posix()
        write_android_project(root,start)
        try:
            proc=subprocess.run(['gradle','--no-daemon','--stacktrace','assembleDebug'],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=900)
        except subprocess.TimeoutExpired: raise HTTPException(504,"Build timed out after 15 minutes")
        if proc.returncode != 0:
            raise HTTPException(500,"Gradle build failed. Server log tail: "+proc.stdout[-5000:])
        apk=root/'app/build/outputs/apk/debug/app-debug.apk'
        if not apk.exists(): raise HTTPException(500,"Build finished but APK output was not found")
        return Response(apk.read_bytes(), media_type='application/vnd.android.package-archive', headers={'Content-Disposition':'attachment; filename="UniversalWebApp-debug.apk"'})
