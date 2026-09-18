from flask import Flask, request, abort
import requests
import base64
import ast
import os
from dotenv import load_dotenv
from linebot.v3 import (
    WebhookHandler
)
from linebot.v3.exceptions import (
    InvalidSignatureError
)
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    MessagingApiBlob,
    ReplyMessageRequest,
    PushMessageRequest,
    TextMessage
)
from linebot.v3.webhooks import (
    MessageEvent,
    TextMessageContent,
    ImageMessageContent,
    StickerMessageContent
)
from openai import OpenAI

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
app = Flask(__name__)

configuration = Configuration(access_token=os.getenv("LINE_ACCESS_TOKEN"))
line_handler = WebhookHandler(os.getenv("LINE_CHANNEL_SECRET"))


@app.route("/callback", methods=['POST'])
def callback():
    # get X-Line-Signature header value
    signature = request.headers['X-Line-Signature']

    # get request body as text
    body = request.get_data(as_text=True)
    app.logger.info("Request body: " + body)

    # handle webhook body
    try:
        line_handler.handle(body, signature)
    except InvalidSignatureError:
        app.logger.info("Invalid signature. Please check your channel access token/channel secret.")
        abort(400)

    return 'OK'


@line_handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event):
    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        print(f"Received message: {event.message.text}")
        # reply_message = generate_response(event.message.text)
        reply_message = f"你說了: {event.message.text}"
        from time import sleep
        sleep(5)
        print(f"Replying with: {reply_message}")
        if reply_message:
            line_bot_api.reply_message_with_http_info(
                ReplyMessageRequest(
                    reply_token=event.reply_token,
                        messages=[TextMessage(
                        text=reply_message,
                        quoteToken=event.message.quote_token
                    )],
                )
            )

@line_handler.add(MessageEvent, message=ImageMessageContent)
def handle_image(event):
    with ApiClient(configuration) as api_client:
        line_bot_blob_api = MessagingApiBlob(api_client)
        line_bot_api = MessagingApi(api_client)
        content = line_bot_blob_api.get_message_content(event.message.id)
        image_path = f"/tmp/{event.message.id}.jpg"
        with open(image_path, 'wb') as f:
            f.write(content)

        reply_message = generate_response_from_image(image_path)
        print(f"Replying with: {reply_message}")
        if reply_message:
            line_bot_api.reply_message_with_http_info(
                ReplyMessageRequest(
                    reply_token=event.reply_token,
                        messages=[TextMessage(
                        text=reply_message,
                        quoteToken=event.message.quote_token
                    )],
                )
            )

@line_handler.add(MessageEvent, message=StickerMessageContent)
def handle_sticker(event):
    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        package_id = event.message.package_id
        sticker_id = event.message.sticker_id
        sticker_path = retrieve_sticker(package_id, sticker_id)
        reply_message = generate_response_from_image(sticker_path)
        print(f"Replying with: {reply_message}")
        if reply_message:
            line_bot_api.reply_message_with_http_info(
                ReplyMessageRequest(
                    reply_token=event.reply_token,
                    messages=[TextMessage(
                        text=reply_message,
                        quoteToken=event.message.quote_token
                    )],
                )
            )

# @line_handler.default()
@line_handler.add(MessageEvent)
def default_handler(event):
    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        reply_message = "不支援的訊息類型。\nこのメッセージタイプはサポートされていません。"
        line_bot_api.reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text=reply_message)]
            )
        )

# def generate_response(message: str) -> str:
#     """Generate a response using OpenAI API."""
#     try:
#         response = client.responses.create(
#             model="gpt-4o-mini",
#             input=[
#                 {
#                     "role": "system", 
#                     "content": "辨識輸入的內容是中文或日文。如果是中文則將內容翻譯為日文，如果是日文則將內容翻譯為中文，如果是其他語言則不翻譯直接輸出。\n" +\
#                         "請注意只使用繁體中文，並符合台灣的語言習慣，請不要使用簡體中文。\n" +\
#                         "只輸出翻譯後的訊息，不要包含其他任何文字或說明。除了翻譯文字外，請依照原訊息的內容輸出。翻譯時請注意不要改變句子的意思。"
#                         ""
#                 },
#                 {
#                     "role": "user", 
#                     "content": message
#                 }
#             ]
#         )
#         return response.output_text
#     except Exception as e:
#         return f"Error generating response: {str(e)}"

def generate_response(message: str) -> str:
    language = identify_language(message)
    language = literal_eval(language)
    print(f"Identified language: {language}")
    if language.get("chinese"):
        translated_message = to_japanese(message)
    elif language.get("japanese"):
        translated_message = to_chinese(message)
    else:
        translated_message = None
    return translated_message

def read_text_from_image(image_path: str) -> str:
    """Generate a response based on an image."""
    try:
        with open(image_path, 'rb') as image_file:
            response = client.responses.create(
                model="gpt-4.1-mini",
                input=[
                    {
                        "role": "system", 
                        "content": "辨識圖片中是否包含文字。如果沒有文字，請直接輸出 '{\"include_text\": False}'。\n" +\
                            "如果有文字請輸出 '{\"include_text\": True, \"text\": \"<圖片中的文字>\"}'。"
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_image",
                                "image_url": read_image_base64(image_path)
                            }
                        ]
                    }
                ]
            )
        return response.output_text
    except Exception as e:
        return f"Error generating response from image: {str(e)}"
    
def literal_eval(text: str) -> dict:
    text = text.replace("true", "True").replace("false", "False")
    return ast.literal_eval(text)
    
def generate_response_from_image(image_path: str) -> str:
    text_result = read_text_from_image(image_path)
    print(f"Text result from image: {text_result}")
    text_result = literal_eval(text_result)
    if text_result.get("text"):
        text = text_result["text"]
        print(f"Extracted text from image: {text}")
        reply_message = generate_response(text)
        return reply_message
    else:
        return None

def retrieve_sticker(package_id: str, sticker_id: str):
    url = f"https://stickershop.line-scdn.net/stickershop/v1/sticker/{sticker_id}/iPhone/sticker@2x.png"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            with open(f"/tmp/sticker_{package_id}_{sticker_id}.png", 'wb') as f:
                f.write(response.content)
            return f"/tmp/sticker_{package_id}_{sticker_id}.png"
        else:
            return f"Failed to retrieve sticker {package_id}:{sticker_id}."
    except Exception as e:
        return f"Error retrieving sticker {package_id}:{sticker_id}: {str(e)}"

def read_image_base64(image_path: str) -> str:
    """Read an image file and return its base64 encoded string."""
    with open(image_path, 'rb') as image_file:
        content = base64.b64encode(image_file.read()).decode('utf-8')
    mime_type = 'image/png' if image_path.endswith('.png') else 'image/jpeg'
    return f"data:{mime_type};base64,{content}"

def to_chinese(text: str) -> str:
    """Translate text to Chinese."""
    try:
        response = client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {
                    "role": "system", 
                    "content": "將輸入的文字翻譯為繁體中文。請注意只使用繁體中文，並符合台灣的語言習慣，請不要使用簡體中文。\n" +\
                        "只輸出翻譯後的訊息，不要包含其他任何文字或說明。除了翻譯文字外，請依照原訊息的內容輸出。"
                },
                {
                    "role": "user", 
                    "content": text
                }
            ]
        )
        return response.output_text
    except Exception as e:
        return f"Error translating to Chinese: {str(e)}"
    
def to_japanese(text: str) -> str:
    """Translate text to Japanese."""
    try:
        response = client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {
                    "role": "system", 
                    "content": "將輸入的文字翻譯為日文。\n" +\
                        "只輸出翻譯後的訊息，不要包含其他任何文字或說明。除了翻譯文字外，請依照原訊息的內容輸出。"
                },
                {
                    "role": "user", 
                    "content": text
                }
            ]
        )
        return response.output_text
    except Exception as e:
        return f"Error translating to Japanese: {str(e)}"
    
def identify_language(text: str) -> str:
    """Identify the language of the input text."""
    try:
        response = client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {
                    "role": "system", 
                    "content": "辨識輸入的內容是中文或日文。如果是中文則輸出 '{\"chinese\": True, \"japanese\": False}'，如果是日文則輸出 '{\"chinese\": False, \"japanese\": True}'，如果是其他語言則輸出 '{\"chinese\": False, \"japanese\": False}'。\n" +\
                            "請只輸出指定的格式，不要包含其他任何文字或說明。"
                },
                {
                    "role": "user", 
                    "content": text
                }
            ]
        )
        return response.output_text
    except Exception as e:
        return f"Error identifying language: {str(e)}"

# if __name__ == "__main__":
#     app.run()