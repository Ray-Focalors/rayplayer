# rename.py


def rename_playlist(playlist, new_name):

    new_name = new_name.strip()

    if not new_name:
        return False

    playlist["name"] = new_name

    return True


def delete_playlist(saved_playlists, playlist):

    if playlist not in saved_playlists:
        return False

    saved_playlists.remove(playlist)

    return True