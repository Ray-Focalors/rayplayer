# shuffle_manager.py

import random


class ShuffleManager:

    def __init__(self):

        self.queue = []

    def generate_queue(
        self,
        total_songs,
        current_index
    ):

        self.queue = list(
            range(total_songs)
        )

        if current_index in self.queue:

            self.queue.remove(
                current_index
            )

        random.shuffle(self.queue)

    def get_next_song(
        self,
        total_songs,
        current_index
    ):

        if not self.queue:

            self.generate_queue(
                total_songs,
                current_index
            )

        return self.queue.pop(0)

    def preview_queue(self):

        return self.queue.copy()