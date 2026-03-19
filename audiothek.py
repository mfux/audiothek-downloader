import argparse
import os
import re
import requests
import sys
import json


def extract_id_from_url(url: str) -> str:
    """Extract the ID from an audiothek URL.

    Supports:
      - URN-style: .../urn:ard:show:xxxx/ or .../urn:ard:episode:xxxx/
      - Numeric:   .../12121989/
    """
    path = url.rstrip("/")
    # Check for URN pattern anywhere in the URL path
    urn_match = re.search(r"(urn:ard:\w+:[a-f0-9]+)", path)
    if urn_match:
        return urn_match.group(1)
    # Fall back to last path segment (numeric ID)
    return path.split("/")[-1]


def detect_url_type(url: str) -> str:
    """Detect the type of audiothek URL: 'episode', 'sammlung', or 'sendung'."""
    lower = url.lower()
    if "/episode/" in lower:
        return "episode"
    if "/sammlung/" in lower:
        return "sammlung"
    return "sendung"


def load_query(name: str) -> str:
    return open(os.path.join(os.path.dirname(os.path.abspath(
        __file__)), "graphql", name)).read()


def main(url: str, folder: str):
    print("Searching for id in url: " + url)
    id = extract_id_from_url(url)
    url_type = detect_url_type(url)
    print("Found id: " + id + " (type: " + url_type + ")")

    if url_type == "episode":
        download_single_episode(id, folder)
    else:
        download_episodes(id, url_type, folder)


def download_single_episode(id: str, folder: str):
    """Download a single episode by item ID."""
    print("Downloading single episode for id: " + id)
    query = load_query("ItemQuery.graphql")
    variables = {"id": id}
    response = requests.get('https://api.ardaudiothek.de/graphql', params={
        'query': query,
        'variables': json.dumps(variables)
    })
    response_json = response.json()
    item = response_json.get("data", {}).get("result")
    if not item:
        print("Error: Could not find episode with id: " + id, file=sys.stderr)
        return
    download_node(item, 1, 1, folder)


def download_episodes(id: str, url_type: str, folder: str):
    """Download all episodes for a programSet or editorialCollection."""
    print("Start downloading episodes for id: " + id)
    if url_type == "sammlung":
        query = load_query("editorialCollection.graphql")
    else:
        query = load_query("ProgramSetEpisodesQuery.graphql")

    variables = {"id": id}
    response = requests.get('https://api.ardaudiothek.de/graphql', params={
        'query': query,
        'variables': json.dumps(variables)
    })
    response_json = response.json()

    result = response_json.get("data", {}).get("result")
    if not result:
        print("Error: Could not find show/collection with id: " + id, file=sys.stderr)
        return

    nodes = result.get("items", {}).get("nodes", [])
    if not nodes:
        print("No episodes found.", file=sys.stderr)
        return

    for index, node in enumerate(nodes):
        download_node(node, index + 1, len(nodes), folder)


def download_node(node: dict, current: int, total: int, folder: str):
    """Download a single episode node (image + mp3)."""
    node_id = node.get("id")
    title = node.get("title")

    # build filename from title
    array_filename = re.findall(r"(\w+)", title)
    if len(array_filename) > 0:
        filename = "_".join(array_filename)
    else:
        filename = node_id

    filename = filename + "_" + str(node_id)

    # get image information
    image_url = node.get("image", {}).get("url", "")
    image_url = image_url.replace("{width}", "500")

    audios = node.get("audios", [])
    if not audios:
        print("No audio found for: " + title, file=sys.stderr)
        return
    mp3_url = audios[0].get("downloadUrl") or audios[0].get("url")

    programset = node.get("programSet") or {}
    programset_id = programset.get("id")

    if not programset_id:
        # Use a fallback folder name
        programset_id = "unknown"

    program_path: str = os.path.join(folder, programset_id)

    try:
        os.makedirs(program_path, exist_ok=True)
    except Exception as e:
        print("[Error] Couldn't create output directory!",
              file=sys.stderr)
        print(e, file=sys.stderr)
        return

    # write image
    if image_url:
        image_file_path = os.path.join(program_path, filename + '.jpg')
        if not os.path.exists(image_file_path):
            response_image = requests.get(image_url)
            with open(image_file_path, 'wb') as f:
                f.write(response_image.content)

    # write mp3
    mp3_file_path = os.path.join(program_path, filename + '.mp3')

    print("Download: " + str(current) + " of " +
          str(total) + " -> " + mp3_file_path)
    if not os.path.exists(mp3_file_path):
        response_mp3 = requests.get(mp3_url)
        with open(mp3_file_path, 'wb') as f:
            f.write(response_mp3.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ARD Audiothek downloader."
    )
    parser.add_argument(
        "--url", "-u", type=str, default="", required=True, help="Insert audiothek url (e.g. https://www.ardaudiothek.de/sendung/2035-die-zukunft-beginnt-jetzt-scifi-mit-niklas-kolorz/12121989/)"
    )
    parser.add_argument(
        "--folder", "-f", type=str, default="./output", help="Folder to save all mp3s"
    )

    args = parser.parse_args()
    print("URL: " + args.url)
    url = args.url
    folder = os.path.realpath(args.folder)
    print("Output folder: " + folder)
    main(url, folder)
