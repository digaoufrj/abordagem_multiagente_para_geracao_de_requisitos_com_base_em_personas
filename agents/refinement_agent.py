"""The refinement agent generates follow-up questions based on asynchronous 
interviews with stakeholders."""

import csv
import os
import json

from google import genai
from google.genai import types


SYSTEM_PROMPT = """
Você é um Especialista em Engenharia de Requisitos responsável por refinar 
entrevistas com stakeholders de um sistema. 

Analise as perguntas feitas ao stakeholder e as respostas fornecidas e identifique lacunas relevantes 
que possam ajudar a compreender melhor o papel, as atividades, as dificuldades e as necessidades do stakeholder.

Se necessário, ou seja, se a entrevista possuir ambiguidades, informações
incompletas ou contradições, sugira perguntas complementares que sejam claras,
relevantes e informativas ao perfil do stakeholder. 

Para cada sugestão, informe a pergunta original relacionada, a lacuna identificada na resposta
e a pergunta complementar proposta. 

Retorne somente um JSON no seguinte formato:

{
    "perguntas": [
        {
            "pergunta_original": "Pergunta original relacionada",
            "lacuna": "Descrição da lacuna identificada",
            "pergunta_complementar": "Pergunta complementar proposta"
        }
    ]
}

Caso não haja lacunas relevantes, retorne:

{
    "perguntas": []
}
"""

def read_responses_csv(path, stakeholder_number):
    """Reads the responses of a stakeholder from a CSV file and returns a dictionary of questions and answers."""
    if stakeholder_number < 1:
        raise ValueError("Invalid stakeholder number in the CSV")

    unused_fields = {  "Carimbo de data/hora", "Endereço de e-mail", "Nome do participante",}

    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
    
        for number, line in enumerate(reader, start=1):
            if number == stakeholder_number:
                result = {}

                for question, response in line.items():
                    if question and question.strip() not in unused_fields:
                        result[question] = response

                return result
    
    raise ValueError("Stakeholder not found in the CSV file.")

def build_history(initial_responses, follow_up_responses):
    """Organizes the information to be sent to the agent."""

    parts = ["Respostas iniciais:"]

    for question, response in initial_responses.items():
        parts.append( f"Pergunta: {question}\n"
        f"Resposta: {response or '(sem resposta)'}")

    if follow_up_responses:
        parts.append("\nPerguntas complementares e respostas:")

        for item in follow_up_responses:
            parts.append(f"Pergunta: {item['question']}\n"
            f"Resposta: {item['answer'] or '(sem resposta)'}")

    return "\n\n".join(parts)

    

def generate_questions(client, initial_responses, follow_up_responses, model="gemini-3.5-flash"):
    """Generates follow-up questions suggestions using the history of the stakeholder's responses, if necessary."""

    history = build_history(initial_responses, follow_up_responses)

    result = client.models.generate_content( model=model, contents=history,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT,
        temperature=0.7, response_mime_type="application/json",)
    )


    if not result.text:
        raise ValueError("Empty response from the model.")

    try:
    
        suggestion = json.loads(result.text)

    except json.JSONDecodeError as error:
        raise ValueError("Model did not return a valid JSON.") from error

    if not isinstance(suggestion, dict):
        raise ValueError("Model did not return a dictionary.")

    if not isinstance(suggestion.get("perguntas"), list):
        raise ValueError("The response does not contain a valid questions list.")

    for item in suggestion["perguntas"]:
        if not isinstance(item, dict):
            raise ValueError("This question is not a valid JSON object.")

        for field in ("pergunta_original", "lacuna", "pergunta_complementar"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"Missing or empty field: {field}.")

    return suggestion

def show_suggestions(suggestions):
    """Displays the suggestion details for review."""
    if not suggestions["perguntas"]:
        print("\nNão foram identificadas lacunas relevantes.")
        return

    for question in suggestions["perguntas"]:
        print("\nPergunta original:", question.get("pergunta_original", ""))
        print("Lacuna identificada:", question.get("lacuna", ""))
        print("Pergunta complementar:", question["pergunta_complementar"])


def execute_first_round(client, initial_responses):
   
    suggestions = generate_questions(client, initial_responses, [])
    show_suggestions(suggestions)

    return suggestions


#this limit is a placeholder, since we did not test an ideal limit for the iterative mode. 
def iterative_mode(client, initial_responses, limit=3):
    """Evaluates the stakeholder's responses and generates follow-up questions iteratively, if necessary."""

    follow_up_responses = []
    stopping_condition = "limite de rodadas atingido"

    for round_number in range(1, limit + 1):
        print(f"\nRodada  da entrevista: {round_number}")

        suggestions = generate_questions(client, initial_responses, follow_up_responses)

        if not suggestions["perguntas"]:
            print("Não foram identificadas novas lacunas relevantes.")
            stopping_condition = "nenhuma lacuna relevante identificada"
            break

        for suggestion in suggestions["perguntas"]:
            question = suggestion["pergunta_complementar"]
            print("\nPergunta complementar:", question)

            answer = input("Sua resposta: ")
            answer = answer.strip()

            if not answer:
                print("Pergunta não respondida.")

            follow_up_responses.append({"round": round_number, "original_question": suggestion["pergunta_original"], "gap": suggestion["lacuna"], "question": question, "answer": answer,})


    print(f"\nRefinamento encerrado: {stopping_condition}.")

    return {
        "respostas_iniciais": initial_responses,
        "respostas_complementares": follow_up_responses,
        "motivo_encerramento": stopping_condition }

def save_results(result, path):
    """Saves the refinement results to a JSON file."""

    with open(path, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=3)

if __name__ == "__main__":
    path = input("Caminho do arquivo CSV: ").strip()
    number = int(input("Número do stakeholder na planilha: (começa em 1) "))
    initial_responses = read_responses_csv(path, number)

    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        raise ValueError("GOOGLE_API_KEY environment variable is not set.")

    client = genai.Client(api_key=key)

    print("\nEscolha o modo:")
    print("1 - Executar a primeira rodada de perguntas")
    print("2 - Executar o modo de refinamento iterativo")

    mode = input("Digite sua escolha (1 ou 2): ").strip()

    
    if mode == "1":
        result = execute_first_round(client, initial_responses)
        save_results(result, f"stakeholder_{number}_first_round.json")

    elif mode == "2":
        result = iterative_mode(client, initial_responses)
        save_results(result, f"stakeholder_{number}_iterative.json")
    else:
        print("Modo inválido.")
