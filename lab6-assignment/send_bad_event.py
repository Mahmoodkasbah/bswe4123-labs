# publishes one broken message, to test that it goes to the dead-letter queues at once
import pika

from messaging import EXCHANGE, connect

with connect() as conn:
    conn.channel().basic_publish(EXCHANGE, "exam.scheduled", body=b"{not json at all",
                                 properties=pika.BasicProperties(delivery_mode=2))
print("published one malformed message")
