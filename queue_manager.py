class QueueManager:
    """
    Spotify-style queue.

    user_queue : songs the user added manually ("Next in queue").
                 These always play before anything else.
    queue      : the automatic "next from playlist" list
                 (playlist order, or shuffled order).
    history    : songs already played (used by Previous).

    Every entry is a song file path.
    """

    def __init__(self):
        self.user_queue = []
        self.queue = []
        self.history = []

    # ---------- automatic (playlist) queue ----------

    def set_queue(self, songs):
        self.queue = list(songs)

    def push_front(self, song):
        """Put a song at the very front of the automatic queue."""
        self.queue.insert(0, song)

    def get_queue(self):
        return self.queue.copy()

    def remove_song(self, index):

        if index < 0 or index >= len(self.queue):
            return None

        return self.queue.pop(index)

    # ---------- user queue ("Add to queue") ----------

    def add_to_queue(self, song):
        self.user_queue.append(song)

    def play_next(self, song):
        self.user_queue.insert(0, song)

    def get_user_queue(self):
        return self.user_queue.copy()

    def remove_user_song(self, index):

        if index < 0 or index >= len(self.user_queue):
            return None

        return self.user_queue.pop(index)

    def clear_user_queue(self):
        self.user_queue.clear()

    # ---------- combined ----------

    def pop_next(self):
        """User-added songs first, then the automatic queue."""

        if self.user_queue:
            return self.user_queue.pop(0)

        if self.queue:
            return self.queue.pop(0)

        return None

    def peek_next(self):

        if self.user_queue:
            return self.user_queue[0]

        if self.queue:
            return self.queue[0]

        return None

    def clear(self):
        self.queue.clear()

    def is_empty(self):
        return not self.user_queue and not self.queue

    def size(self):
        return len(self.user_queue) + len(self.queue)

    # ---------- history ----------

    def add_history(self, song):
        self.history.append(song)

    def pop_history(self):

        if not self.history:
            return None

        return self.history.pop()

    def clear_history(self):
        self.history.clear()

    def get_history(self):
        return self.history.copy()
