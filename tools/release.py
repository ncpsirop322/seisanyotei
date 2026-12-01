#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生産スケジュール リリース用スクリプト（Production_Schedule）

毎回の更新で行う定型作業をまとめて実行する。
  1. Production_Schedule.html の版番号（APP_VERSION と <meta name="version">）を書き換える
  2. docs/02_設計仕様.md の「対象」行の版番号を書き換える
  3. versions/ に保管用コピーを作る
       Production_Schedule_<版>.html / Production_Schedule_<版>.md（変更点）/ 02_設計仕様_<版>.md
  4. CHANGELOG.md の先頭（最新の版の上）に変更点を追記する
  5. 作業ログ.md の末尾に1行追記する（過去の行は書き換えない）
  6. （--git のとき）main から v<版> ブランチを作り、コミット・プッシュし、main へのプルリクを作る。
     作られたプルリク番号を作業ログに書き込んで、もう一度コミット・プッシュする

前提
  - リポジトリ（ncpsirop322/seisanyotei）を clone したフォルダで実行する（--repo で指定も可）
  - アプリ本体の変更（Production_Schedule.html の中身）と、設計仕様書の本文の更新は、先に済ませておく
  - --git を使う場合は git と gh（REST API が使えること）が必要。GraphQL は使わない

使い方（例）
  python3 tools/release.py --version 0.8.0.4 --title "作業一覧の○○を調整" \
      --notes notes.md --log "作業一覧の○○を調整" --git \
      --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"

  notes.md には変更点の本文を書く（見出し「## 版（日付）」は不要。スクリプトが付ける）。例：
      ### 変更点
      - ○○を△△にした。
      ### 変更なし
      - 計算は変更なし。

  --dry-run を付けると、ファイルを書き換えずに、行う内容だけを表示する。

バージョンの付け方（CHANGELOG.md の「バージョンの付け方」と同じ）
  メジャー：正規リリース（1.0.0.0 で正式版）
  マイナー：機能の追加・削除、保存データの形の変更
  ビルド　：計算や動きが変わる仕様変更・不具合修正
  リビジョン：見た目・文言・サンプル値など、計算や動きが変わらない修正
  ある桁を上げたら、それより右の桁は 0 に戻す。
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

APP = 'Production_Schedule.html'
SPEC = os.path.join('docs', '02_設計仕様.md')
CHANGELOG = 'CHANGELOG.md'
WORKLOG = '作業ログ.md'
REPO_SLUG = 'ncpsirop322/seisanyotei'
VER_RE = re.compile(r'^\d+\.\d+\.\d+\.\d+$')


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def write(p, s, dry):
    if dry:
        print(f'  [dry-run] 書き込み: {p}')
        return
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(s)


def run(cmd, dry, check=True, capture=False):
    print('  $ ' + ' '.join(cmd))
    if dry:
        return ''
    r = subprocess.run(cmd, check=check, text=True, capture_output=capture)
    return r.stdout if capture else ''


def vtuple(v):
    return tuple(int(x) for x in v.split('.'))


def main():
    ap = argparse.ArgumentParser(description='生産スケジュールのリリース作業（版番号・保管用コピー・CHANGELOG・作業ログ・プルリク）')
    ap.add_argument('--version', required=True, help='新しい版（例：0.8.0.4）')
    ap.add_argument('--title', required=True, help='変更の要約（CHANGELOG の1行目・コミット・プルリクのタイトル）')
    ap.add_argument('--notes', required=True, help='変更点の本文を書いたマークダウンファイル')
    ap.add_argument('--log', help='作業ログに書く内容（省略時は --title）')
    ap.add_argument('--files', help='作業ログの「変更したファイル」欄（省略時は標準の一覧）')
    ap.add_argument('--date', help='日付（YYYY-MM-DD。省略時は今日）')
    ap.add_argument('--time', help='作業ログの時刻（HH:MM。省略時は今の時刻）')
    ap.add_argument('--repo', default='.', help='リポジトリのフォルダ（既定：今のフォルダ）')
    ap.add_argument('--git', action='store_true', help='ブランチ作成・コミット・プッシュ・プルリク作成まで行う')
    ap.add_argument('--base', default='main', help='プルリクの取り込み先（既定：main）')
    ap.add_argument('--trailer', action='append', default=[], help='コミット・プルリク本文の末尾に付ける行（複数可）')
    ap.add_argument('--dry-run', action='store_true', help='書き換えずに内容だけ表示')
    a = ap.parse_args()

    if not VER_RE.match(a.version):
        sys.exit('版は 0.0.0.0 の形で指定してください')
    notes_path = os.path.abspath(a.notes)
    os.chdir(a.repo)
    for p in (APP, SPEC, CHANGELOG, WORKLOG):
        if not os.path.exists(p):
            sys.exit(f'{p} が見つかりません。リポジトリのフォルダで実行してください')
    dry = a.dry_run
    now = dt.datetime.now()
    date = a.date or now.strftime('%Y-%m-%d')
    hhmm = a.time or now.strftime('%H:%M')
    ver = a.version
    notes = read(notes_path).strip() + '\n'

    # ---- git：ブランチを先に作る（main の最新から）
    branch = f'v{ver}'
    if a.git:
        print('■ ブランチを作成')
        run(['git', 'fetch', '--depth=20', 'origin', a.base], dry)
        run(['git', 'checkout', '-B', branch, f'origin/{a.base}'], dry)
        # 手元で済ませたアプリ・仕様書の変更は、作業ツリーにそのまま残る（checkout -B は未コミットの変更を保持）

    # ---- 1. アプリの版番号
    print('■ 版番号を書き換え')
    s = read(APP)
    m = re.search(r"const APP_VERSION = '([0-9.]+)';", s)
    if not m:
        sys.exit('Production_Schedule.html に APP_VERSION が見つかりません')
    cur = m.group(1)
    print(f'  現在の版：{cur} → 新しい版：{ver}')
    if vtuple(ver) <= vtuple(cur):
        print('  ※ 注意：新しい版が現在の版以下です（作り直しなど意図した場合のみ続けてください）')
    s = s.replace(m.group(0), f"const APP_VERSION = '{ver}';")
    s, n = re.subn(r'<meta name="version" content="[0-9.]+">', f'<meta name="version" content="{ver}">', s)
    if n != 1:
        sys.exit('<meta name="version"> が見つかりません')
    write(APP, s, dry)

    # ---- 2. 設計仕様書の「対象」行
    sp = read(SPEC)
    sp2, n = re.subn(r'(\| 対象 \| `Production_Schedule\.html`（アプリ v)[0-9.]+(）)', rf'\g<1>{ver}\g<2>', sp)
    if n != 1:
        print('  ※ 設計仕様書の「対象」行が見つからないため、版番号は書き換えていません')
    else:
        write(SPEC, sp2, dry)

    # ---- 3. 保管用コピー
    print('■ versions/ に保管用コピー')
    os.makedirs('versions', exist_ok=True)
    head = f'## {ver}（{date}）\n\n{a.title}\n\n'
    entry = head + notes
    for src, dst in ((APP, f'versions/Production_Schedule_{ver}.html'), (SPEC, f'versions/02_設計仕様_{ver}.md')):
        if dry:
            print(f'  [dry-run] コピー: {src} → {dst}')
        else:
            shutil.copyfile(src, dst)
    write(f'versions/Production_Schedule_{ver}.md', f'# Production_Schedule {ver} 変更点\n\n{a.title}\n\n{notes}', dry)

    # ---- 4. CHANGELOG（最初の「## 数字」見出しの前に入れる）
    print('■ CHANGELOG.md に追記')
    c = read(CHANGELOG)
    m = re.search(r'^## \d+\.\d+\.\d+\.\d+', c, re.M)
    if m:
        c = c[:m.start()] + entry + '\n---\n\n' + c[m.start():]
    else:
        c = c.rstrip('\n') + '\n\n---\n\n' + entry
    write(CHANGELOG, c, dry)

    # ---- 5. 作業ログ（末尾に1行）
    print('■ 作業ログ.md に追記')
    files = a.files or (f'Production_Schedule.html、CHANGELOG.md、docs/02_設計仕様.md、versions/Production_Schedule_{ver}.html・.md、'
                        f'versions/02_設計仕様_{ver}.md（新規）、作業ログ.md')
    pr_mark = '（プルリク #PR）' if a.git else ''
    line = f'| {date} {hhmm} | {ver} | {a.log or a.title} | {files}{pr_mark} |\n'
    w = read(WORKLOG).rstrip('\n') + '\n' + line
    write(WORKLOG, w, dry)

    # ---- 6. git：コミット・プッシュ・プルリク
    if a.git:
        print('■ コミット・プッシュ・プルリク')
        trailer = ('\n\n' + '\n'.join(a.trailer)) if a.trailer else ''
        run(['git', 'add', '-A'], dry)
        run(['git', 'commit', '-q', '-m', f'v{ver} {a.title}{trailer}'], dry)
        run(['git', '-c', 'push.negotiate=true', 'push', '-u', 'origin', branch], dry)
        body = notes + (('\n' + '\n'.join(a.trailer)) if a.trailer else '')
        out = run(['gh', 'api', f'repos/{REPO_SLUG}/pulls', '-f', f'title=v{ver} {a.title}', '-f', f'head={branch}',
                   '-f', f'base={a.base}', '-f', f'body={body}'], dry, capture=True)
        num = json.loads(out)['number'] if out else 'PR'
        print(f'  プルリク #{num}：https://github.com/{REPO_SLUG}/pull/{num}')
        if not dry:
            w = read(WORKLOG).replace('（プルリク #PR）', f'（プルリク #{num}）')
            write(WORKLOG, w, dry)
            run(['git', 'commit', '-qam', f'作業ログにプルリク番号を追記{trailer}'], dry)
            run(['git', '-c', 'push.negotiate=true', 'push'], dry)

    print('\n■ PC の「生産スケジュール」フォルダへ反映するファイル')
    for p in (APP, CHANGELOG, WORKLOG, SPEC, f'versions/Production_Schedule_{ver}.html',
              f'versions/Production_Schedule_{ver}.md', f'versions/02_設計仕様_{ver}.md'):
        print('  ' + p)
    print('完了')


if __name__ == '__main__':
    main()
